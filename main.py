import os
from datetime import datetime
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Depends
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker, Session

# 1. Ma'lumotlar bazasiga ulanish (Neon PostgreSQL yoki lokal fallback)
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./cloudx_local.db")

# Render/Neon postgres:// manzilini SQLAlchemy uchun postgresql:// ga moslash
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# 2. MI1 da loyihalashtirilgan cloud_items jadvali modeli
class CloudItemDB(Base):
    __tablename__ = "cloud_items"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String(50), default="pending")      # pending, active, completed
    priority = Column(String(50), default="medium")   # low, medium, high
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

# Jadvalni bazada avtomatik yaratish
Base.metadata.create_all(bind=engine)

# 3. Pydantic validatsiya sxemalari
class ItemCreate(BaseModel):
    title: str
    description: Optional[str] = ""
    status: Optional[str] = "pending"
    priority: Optional[str] = "medium"

class ItemUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    priority: Optional[str] = None

class ItemResponse(BaseModel):
    id: int
    title: str
    description: Optional[str]
    status: str
    priority: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

# 4. FastAPI ilovasi
app = FastAPI(
    title="CloudX API",
    description="End-to-end bulutli ilova boshqaruv tizimi (MI2 Prototip)",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Frontend sahifasini ochish
@app.get("/", include_in_schema=False)
def read_root():
    return FileResponse("index.html")

# Monitoring uchun Health Check nuqtasi
@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    try:
        db.execute("SELECT 1")
        db_status = "connected"
    except Exception:
        db_status = "error"
    return {
        "status": "ok",
        "service": "CloudX Backend",
        "database": db_status,
        "timestamp": datetime.utcnow().isoformat()
    }

# Barcha yozuvlarni olish (READ)
@app.get("/items", response_model=List[ItemResponse])
def get_items(db: Session = Depends(get_db)):
    return db.query(CloudItemDB).order_by(CloudItemDB.id.desc()).all()

# Bitta yozuvni olish (READ ONE)
@app.get("/items/{item_id}", response_model=ItemResponse)
def get_item(item_id: int, db: Session = Depends(get_db)):
    item = db.query(CloudItemDB).filter(CloudItemDB.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Yozuv topilmadi")
    return item

# Yangi yozuv yaratish (CREATE)
@app.post("/items", response_model=ItemResponse, status_code=201)
def create_item(item: ItemCreate, db: Session = Depends(get_db)):
    new_item = CloudItemDB(**item.model_dump())
    db.add(new_item)
    db.commit()
    db.refresh(new_item)
    return new_item

# Yozuvni yangilash (UPDATE)
@app.put("/items/{item_id}", response_model=ItemResponse)
def update_item(item_id: int, item_data: ItemUpdate, db: Session = Depends(get_db)):
    item = db.query(CloudItemDB).filter(CloudItemDB.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Yozuv topilmadi")
    
    update_dict = item_data.model_dump(exclude_unset=True)
    for key, value in update_dict.items():
        setattr(item, key, value)
    
    item.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(item)
    return item

# Yozuvni o'chirish (DELETE)
@app.delete("/items/{item_id}")
def delete_item(item_id: int, db: Session = Depends(get_db)):
    item = db.query(CloudItemDB).filter(CloudItemDB.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Yozuv topilmadi")
    db.delete(item)
    db.commit()
    return {"message": "Muvaffaqiyatli o'chirildi", "id": item_id}