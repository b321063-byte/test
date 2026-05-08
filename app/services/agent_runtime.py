from typing import Dict, Any, AsyncGenerator


class AgentRuntime:
    def __init__(self):
        self.agents = {}

    def register(self, agent):
        self.agents[agent.agent_id] = agent

    async def send(self, agent_id: str, message: Dict[str, Any], session_id: str = None):
        agent = self.agents.get(agent_id)
        if not agent:
            raise ValueError(f"Agent {agent_id} not registered")

        return await agent.on_message(message)

    async def stream(
        self,
        agent_id: str,
        message: Dict[str, Any],
        session_id: str = None
    ) -> AsyncGenerator[Dict[str, Any], None]:
        
        current_agent_id = agent_id
        current_message = message

        while True:
            agent = self.agents[current_agent_id]
            result = await agent.on_message(current_message)

            yield result

            if "route_to" not in result:
                break

            current_agent_id = result["route_to"]
            current_message = result["payload"]
