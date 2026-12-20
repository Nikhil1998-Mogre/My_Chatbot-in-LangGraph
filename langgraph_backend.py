from langgraph.graph import StateGraph, START, END
from typing import TypedDict, Annotated
from langchain_core.messages import BaseMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph.message import add_messages
from dotenv import load_dotenv
import os


load_dotenv()


llm = ChatOpenAI(
    model="gpt-4.1-mini",                 # use a model name your provider supports
    api_key=os.getenv("OPENAI_API_KEY"),  # your euri key from .env
    base_url="https://api.euron.one/api/v1/euri", 
)

class ChatState(TypedDict):

    messages: Annotated[list[BaseMessage], add_messages]


def chat_node(state):
    messages = state['messages']

    response = llm.invoke(messages)

    return {'messages': [response]}

checkpointer = InMemorySaver()

graph = StateGraph(ChatState)
graph.add_node("chat_node", chat_node)
graph.add_edge(START, "chat_node")
graph.add_edge("chat_node", END)

chatbot = graph.compile(checkpointer=checkpointer)

