"""Session stand-in shared by unit tests. test_conversation.py covers the real SDK session."""
import asyncio

from livekit.agents.llm import ChatContext


class Session:
    """Records what the caller would hear and which agent is in charge."""
    def __init__(self):
        self.history, self.spoken, self.current_agent, self.closed = ChatContext(), [], None, False

    def say(self, text, **_):
        self.spoken.append(text)
        self.history.add_message(role="assistant", content=text)
        done = asyncio.get_running_loop().create_future()
        done.set_result(None)
        done.interrupted = False
        return done

    def generate_reply(self, **_):
        pass

    def update_agent(self, agent):
        self.current_agent = agent

    def shutdown(self, **_):
        self.closed = True


def attach(agent_type, state, session):
    agent = type(agent_type.__name__, (agent_type,), {"session": property(lambda self: session)})(state)
    session.current_agent = agent
    return agent
