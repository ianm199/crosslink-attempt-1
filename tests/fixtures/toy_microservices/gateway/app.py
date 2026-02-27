from flask import Flask, jsonify
import requests
import logging

app = Flask(__name__)
logger = logging.getLogger(__name__)


@app.route("/users", methods=["GET"])
def get_users():
    logger.info("Fetching users")
    response = requests.get("http://user-service:8080/users")
    return jsonify(response.json())


@app.route("/orders", methods=["GET"])
def get_orders():
    logger.info("Fetching orders")
    response = requests.get("http://order-service:8081/orders")
    return jsonify(response.json())
