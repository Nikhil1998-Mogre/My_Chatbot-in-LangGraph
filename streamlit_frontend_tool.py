# CHANGE 1: load .env FIRST, before the langgraph / langchain imports
from dotenv import load_dotenv
load_dotenv()

import streamlit as st
from langgraph_tool_backend import chatbot, retrieve_all_threads
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
import uuid

# =========================== Utilities ===========================
def generate_thread_id():
    return uuid.uuid4()

def reset_chat():
    thread_id = generate_thread_id()
    st.session_state["thread_id"] = thread_id
    add_thread(thread_id)
    st.session_state["message_history"] = []

def add_thread(thread_id):
    if thread_id not in st.session_state["chat_threads"]:
        st.session_state["chat_threads"].append(thread_id)

def load_conversation(thread_id):
    state = chatbot.get_state(config={"configurable": {"thread_id": thread_id}})
    # Check if messages key exists in state values, return empty list if not
    return state.values.get("messages", [])

# CHANGE 2: title helper functions
def make_title(text, max_len=30):
    text = " ".join(text.split())  # remove newlines / extra spaces
    return text if len(text) <= max_len else text[:max_len].rstrip() + "..."

def get_thread_title(thread_id):
    titles = st.session_state["thread_titles"]

    if thread_id in titles:
        return titles[thread_id]

    # older thread (loaded from DB): use its first user message
    messages = load_conversation(thread_id)
    first_user_msg = next(
        (m.content for m in messages if isinstance(m, HumanMessage)), None
    )

    if first_user_msg is None:
        return "New Chat"  # empty chat, don't cache

    titles[thread_id] = make_title(first_user_msg)
    return titles[thread_id]

# CHANGE A: helpers for ordering conversations by recency
def bump_thread(thread_id):
    """Move a thread to the end of the list (= top of the sidebar)."""
    threads = st.session_state["chat_threads"]
    if thread_id in threads:
        threads.remove(thread_id)
    threads.append(thread_id)

def sort_threads_by_recent(threads):
    """Oldest first, newest last, using each thread's last checkpoint time."""
    def last_updated(tid):
        try:
            state = chatbot.get_state(config={"configurable": {"thread_id": tid}})
            return state.created_at or ""
        except Exception:
            return ""
    return sorted(threads, key=last_updated)

# ======================= Session Initialization ===================
if "message_history" not in st.session_state:
    st.session_state["message_history"] = []

if "thread_id" not in st.session_state:
    st.session_state["thread_id"] = generate_thread_id()

# CHANGE B: sort saved threads by recency when the app starts
if "chat_threads" not in st.session_state:
    st.session_state["chat_threads"] = sort_threads_by_recent(retrieve_all_threads())

# CHANGE 3: storage for titles
if "thread_titles" not in st.session_state:
    st.session_state["thread_titles"] = {}

add_thread(st.session_state["thread_id"])

# ============================ Sidebar ============================
st.sidebar.title("LangGraph Chatbot")

if st.sidebar.button("New Chat"):
    reset_chat()

st.sidebar.header("My Conversations")
for thread_id in st.session_state["chat_threads"][::-1]:
    # CHANGE 4: show the title instead of the UUID, and add a unique key
    if st.sidebar.button(get_thread_title(thread_id), key=f"thread_{thread_id}"):
        st.session_state["thread_id"] = thread_id
        messages = load_conversation(thread_id)

        temp_messages = []
        for msg in messages:
            # CHANGE 5: skip tool results and empty tool-call messages
            if isinstance(msg, ToolMessage):
                continue
            if isinstance(msg, AIMessage) and not msg.content:
                continue
            role = "user" if isinstance(msg, HumanMessage) else "assistant"
            temp_messages.append({"role": role, "content": msg.content})
        st.session_state["message_history"] = temp_messages

# ============================ Main UI ============================

# Render history
for message in st.session_state["message_history"]:
    with st.chat_message(message["role"]):
        st.text(message["content"])

user_input = st.chat_input("Type here")

if user_input:
    # Show user's message
    st.session_state["message_history"].append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.text(user_input)

    CONFIG = {
        "configurable": {"thread_id": st.session_state["thread_id"]},
        "metadata": {"thread_id": st.session_state["thread_id"]},
        "run_name": "chat_turn",
    }

    # Assistant streaming block
    with st.chat_message("assistant"):
        # Use a mutable holder so the generator can set/modify it
        status_holder = {"box": None}

        def ai_only_stream():
            for message_chunk, metadata in chatbot.stream(
                {"messages": [HumanMessage(content=user_input)]},
                config=CONFIG,
                stream_mode="messages",
            ):
                # Lazily create & update the SAME status container when any tool runs
                if isinstance(message_chunk, ToolMessage):
                    tool_name = getattr(message_chunk, "name", "tool")
                    if status_holder["box"] is None:
                        status_holder["box"] = st.status(
                            f"🔧 Using `{tool_name}` …", expanded=True
                        )
                    else:
                        status_holder["box"].update(
                            label=f"🔧 Using `{tool_name}` …",
                            state="running",
                            expanded=True,
                        )

                # Stream ONLY assistant tokens
                if isinstance(message_chunk, AIMessage):
                    yield message_chunk.content

        ai_message = st.write_stream(ai_only_stream())

        # Finalize only if a tool was actually used
        if status_holder["box"] is not None:
            status_holder["box"].update(
                label="✅ Tool finished", state="complete", expanded=False
            )

    # Save assistant message
    st.session_state["message_history"].append(
        {"role": "assistant", "content": ai_message}
    )

    # CHANGE C: name the chat after its first message
    if st.session_state["thread_id"] not in st.session_state["thread_titles"]:
        st.session_state["thread_titles"][st.session_state["thread_id"]] = make_title(user_input)

    # CHANGE C: move this chat to the top, then refresh the sidebar
    bump_thread(st.session_state["thread_id"])
    st.rerun()