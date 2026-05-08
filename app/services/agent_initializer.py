from app.services.agent_runtime import AgentRuntime
from app.agents.draft_supervisor import DraftSupervisorAgent
from app.agents.form_creator_agent import FormCreatorAgent
from app.agents.document_composer_agent import DocumentComposerAgent

def initialize_agents():
    runtime = AgentRuntime()
    supervisor_agent = DraftSupervisorAgent()
    form_creator_agent = FormCreatorAgent()
    document_composer_agent = DocumentComposerAgent()
    runtime.register(supervisor_agent)
    runtime.register(form_creator_agent)
    runtime.register(document_composer_agent)
    return runtime