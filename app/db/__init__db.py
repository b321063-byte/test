import os
from motor.motor_asyncio import AsyncIOMotorClient
from beanie import init_beanie
from dotenv import load_dotenv
# from app.models.version import DraftVersion
from app.models.document import DocumentMetadata
from app.models.draft import DraftMetadata, DraftVersion
from app.models.user import User
from app.models.template import TemplateCache
from app.models.subscription import MarketplaceSubscription, MarketplaceOperation 
from app.models.chat import ChatHistory 
from app.models.support_ticket import SupportTicket


load_dotenv()

async def init_db():
    client = AsyncIOMotorClient(os.getenv("MONGODB_URI"))
    await init_beanie(
        database=client[os.getenv("DATABASE_NAME")],
        document_models=[
            DraftVersion,
            DocumentMetadata,
            DraftMetadata,
            User,
            TemplateCache,
            MarketplaceSubscription,  
            MarketplaceOperation,
            ChatHistory, 
            SupportTicket
        ],
    )
