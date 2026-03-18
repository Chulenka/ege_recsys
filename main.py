from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
from passlib.context import CryptContext
import random

import models, schemas, database
from database import engine

# Создаем все таблицы
models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="ЕГЭ Тренажер - Рекомендательная система")
app.mount("/static", StaticFiles(directory="static"), name="static")

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Заполнение базы данных
def seed_database(db: Session):
    if db.query(models.Subject).count() == 0:
        subjects_data = {
            "Математика": ["1. Планиметрия", "2. Векторы", "3. Стереометрия", "4. Базовая вероятность", "5. Сложная вероятность", "6. Уравнения", "7. Вычисления", "8. Производная", "9. Прикладные задачи", "10. Текстовые задачи", "11. Графики", "12. Экстремумы"],
            "Русский язык": ["1. Текст", "2. Паронимы", "3. Орфоэпия", "4. Ударения", "5. Приставки", "6. Суффиксы", "7. Н и НН", "8. Пунктуация", "9. Сложное предложение", "10. Речь", "11. Грамматика", "12. Сочинение (тест)"],
            "Физика": ["1. Кинематика", "2. Динамика", "3. Законы сохранения", "4. Статика", "5. МКТ", "6. Термодинамика", "7. Электростатика", "8. Постоянный ток", "9. Магнетизм", "10. Колебания", "11. Оптика", "12. Квантовая физика"]
        }
        
        for subj_name, topics in subjects_data.items():
            subj = models.Subject(name=subj_name)
            db.add(subj)
            db.commit()
            db.refresh(subj)
            
            for t_name in topics:
                topic = models.Topic(name=t_name, subject_id=subj.id)
                db.add(topic)
                db.commit()
                db.refresh(topic)
                
                for i in range(1, 11):
                    task = models.Task(
                        topic_id=topic.id,
                        question_text=f"Предмет: {subj_name}\nТема: {t_name}\nЗадача №{i}. \nЭто автоматически сгенерированный длинный текст задания для проверки работы интерфейса и алгоритма рекомендаций. Найдите правильный ответ.",
                        correct_answer=str(random.randint(1, 4))
                    )
                    db.add(task)
            db.commit()

db_session = database.SessionLocal()
seed_database(db_session)
db_session.close()

# API Эндпоинты
@app.post("/register")
def register(user: schemas.UserAuth, db: Session = Depends(database.get_db)):
    if db.query(models.User).filter(models.User.username == user.username).first():
        raise HTTPException(status_code=400, detail="Пользователь уже существует")
    hashed_pwd = pwd_context.hash(user.password)
    new_user = models.User(username=user.username, password_hash=hashed_pwd)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return {"user_id": new_user.id, "username": new_user.username}

@app.post("/login")
def login(user: schemas.UserAuth, db: Session = Depends(database.get_db)):
    db_user = db.query(models.User).filter(models.User.username == user.username).first()
    if not db_user or not pwd_context.verify(user.password, db_user.password_hash):
        raise HTTPException(status_code=400, detail="Неверное имя пользователя или пароль")
    return {"user_id": db_user.id, "username": db_user.username}

@app.get("/subjects")
def get_subjects(db: Session = Depends(database.get_db)):
    return db.query(models.Subject).all()

@app.get("/stats/{user_id}")
def get_stats(user_id: int, subject_id: int = Query(...), db: Session = Depends(database.get_db)):
    topics = db.query(models.Topic).filter(models.Topic.subject_id == subject_id).all()
    stats = []
    for topic in topics:
        total = db.query(models.Attempt).join(models.Task).filter(models.Attempt.user_id == user_id, models.Task.topic_id == topic.id).count()
        correct = db.query(models.Attempt).join(models.Task).filter(models.Attempt.user_id == user_id, models.Task.topic_id == topic.id, models.Attempt.is_correct == True).count()
        success_rate = int((correct / total * 100)) if total > 0 else 0
        stats.append({"topic_id": topic.id, "name": topic.name, "success_rate": success_rate, "total_attempts": total})
    return stats

@app.get("/task/{user_id}", response_model=schemas.TaskResponse)
def get_task(user_id: int, subject_id: int = Query(...), mode: str = Query("smart"), topic_ids: str = Query(""), db: Session = Depends(database.get_db)):
    task = None
    solved_task_ids_query = db.query(models.Attempt.task_id).filter(models.Attempt.user_id == user_id, models.Attempt.is_correct == True).all()
    solved_task_ids = [t[0] for t in solved_task_ids_query]

    if mode == "random":
        task = db.query(models.Task).join(models.Topic).filter(models.Topic.subject_id == subject_id).order_by(func.random()).first()
    elif mode == "specific" and topic_ids:
        t_ids = [int(x) for x in topic_ids.split(",") if x.isdigit()]
        task = db.query(models.Task).filter(models.Task.topic_id.in_(t_ids), models.Task.id.notin_(solved_task_ids)).order_by(func.random()).first()
        if not task:
            task = db.query(models.Task).filter(models.Task.topic_id.in_(t_ids)).order_by(func.random()).first()
    else:
        topics = db.query(models.Topic).filter(models.Topic.subject_id == subject_id).all()
        topic_stats = {}
        for topic in topics:
            total = db.query(models.Attempt).join(models.Task).filter(models.Attempt.user_id == user_id, models.Task.topic_id == topic.id).count()
            correct = db.query(models.Attempt).join(models.Task).filter(models.Attempt.user_id == user_id, models.Task.topic_id == topic.id, models.Attempt.is_correct == True).count()
            rate = (correct / total) if total > 0 else 0.0
            topic_stats[topic.id] = {"rate": rate, "total": total}

        in_progress = [t_id for t_id, stat in topic_stats.items() if stat["rate"] < 0.8]
        if in_progress:
            in_progress.sort(key=lambda t_id: topic_stats[t_id]["rate"])
            recommended_topic_id = random.choice(in_progress[:3])
        else:
            recommended_topic_id = sorted(topic_stats.items(), key=lambda x: x[1]['total'])[0][0]

        task = db.query(models.Task).filter(models.Task.topic_id == recommended_topic_id, models.Task.id.notin_(solved_task_ids)).first()

    if not task:
        task = db.query(models.Task).join(models.Topic).filter(models.Topic.subject_id == subject_id).order_by(func.random()).first()

    topic = db.query(models.Topic).filter(models.Topic.id == task.topic_id).first()
    return {"id": task.id, "topic_name": topic.name, "question_text": task.question_text}

@app.post("/answer")
def submit_answer(data: schemas.AnswerSubmit, db: Session = Depends(database.get_db)):
    task = db.query(models.Task).filter(models.Task.id == data.task_id).first()
    is_correct = (task.correct_answer.strip().lower() == data.answer.strip().lower())
    attempt = models.Attempt(user_id=data.user_id, task_id=data.task_id, is_correct=is_correct)
    db.add(attempt)
    db.commit()
    return {"is_correct": is_correct, "correct_answer": task.correct_answer if not is_correct else None}