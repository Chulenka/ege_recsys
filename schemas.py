from pydantic import BaseModel

class UserAuth(BaseModel):
    username: str
    password: str

class AnswerSubmit(BaseModel):
    user_id: int
    task_id: int
    answer: str

class TaskResponse(BaseModel):
    id: int
    topic_name: str
    question_text: str

    class Config:
        from_attributes = True  # Исправили старый orm_mode на новый