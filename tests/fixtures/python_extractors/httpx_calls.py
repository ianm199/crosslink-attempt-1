import httpx

response = httpx.get("http://some-service/api/items")
response = httpx.post("http://some-service/api/items", json={"name": "widget"})
response = httpx.put("http://some-service/api/items/1", json={"name": "updated"})
