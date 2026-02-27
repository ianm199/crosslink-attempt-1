import requests

response = requests.get("http://user-service:8080/users")
response = requests.post("http://order-service:8081/orders", json={"item": "widget"})
