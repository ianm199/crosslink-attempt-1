from fastapi import FastAPI

app = FastAPI()


@app.get("/users")
def get_users():
    pass


@app.post("/users")
def create_user():
    pass


@app.delete("/users/{user_id}")
def delete_user(user_id: int):
    pass
