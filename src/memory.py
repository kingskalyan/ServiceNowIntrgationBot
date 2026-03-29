from sqlalchemy import create_engine, Column, Integer, String, Text
from sqlalchemy.orm import declarative_base, sessionmaker
from src.config import settings

Base = declarative_base()

class Message(Base):
    __tablename__ = 'messages'
    id = Column(Integer, primary_key=True)
    user_id = Column(String(50), index=True)
    role = Column(String(20))
    text = Column(Text)

class TrackedTicket(Base):
    __tablename__ = 'tracked_tickets'
    id = Column(Integer, primary_key=True)
    user_id = Column(String(50), index=True)
    ticket_number = Column(String(50), unique=True, index=True)
    last_updated = Column(String(50))

engine = create_engine(settings.database_url, connect_args={"check_same_thread": False} if "sqlite" in settings.database_url else {})
Base.metadata.create_all(engine)
SessionLocal = sessionmaker(bind=engine)

def add_message(user_id: str, role: str, text: str):
    session = SessionLocal()
    try:
        msg = Message(user_id=user_id, role=role, text=text)
        session.add(msg)
        session.commit()
    finally:
        session.close()

def get_history(user_id: str):
    session = SessionLocal()
    try:
        messages = session.query(Message).filter_by(user_id=user_id).order_by(Message.id).all()
        history = []
        for msg in messages:
            role = msg.role if msg.role != "model" else "assistant"
            history.append({
                "role": role,
                "content": msg.text
            })
        return history
    finally:
        session.close()

def clear_history(user_id: str):
    session = SessionLocal()
    try:
        session.query(Message).filter_by(user_id=user_id).delete()
        session.commit()
    finally:
        session.close()

def add_tracked_ticket(user_id: str, ticket_number: str, last_updated: str):
    session = SessionLocal()
    try:
        if not session.query(TrackedTicket).filter_by(ticket_number=ticket_number).first():
            ticket = TrackedTicket(user_id=user_id, ticket_number=ticket_number, last_updated=last_updated)
            session.add(ticket)
            session.commit()
    finally:
        session.close()

def get_all_tracked_tickets():
    session = SessionLocal()
    try:
        tickets = session.query(TrackedTicket).all()
        return [{"ticket_number": t.ticket_number, "user_id": t.user_id, "last_updated": t.last_updated} for t in tickets]
    finally:
        session.close()
        
def update_ticket_timestamp(ticket_number: str, last_updated: str):
    session = SessionLocal()
    try:
        ticket = session.query(TrackedTicket).filter_by(ticket_number=ticket_number).first()
        if ticket:
            ticket.last_updated = last_updated
            session.commit()
    finally:
        session.close()
