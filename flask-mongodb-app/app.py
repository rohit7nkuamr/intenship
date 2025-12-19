from flask import Flask, request, jsonify
from pymongo import MongoClient
from datetime import datetime
import os

app = Flask(__name__)

# grab mongo URI from env vars - this way it works both locally and in k8s
# defaults to localhost for local testing
mongo_uri = os.environ.get("MONGODB_URI", "mongodb://localhost:27017/")
client = MongoClient(mongo_uri)

db = client.flask_db
collection = db.data

@app.route('/')
def index():
    # just a simple health check endpoint
    return f"Welcome to the Flask app! The current time is: {datetime.now()}"

@app.route('/data', methods=['GET', 'POST'])
def data():
    if request.method == 'POST':
        # got a POST, so insert the json into mongo
        data = request.get_json()
        collection.insert_one(data)
        return jsonify({"status": "Data inserted"}), 201
    
    elif request.method == 'GET':
        # GET request - pull everything from the collection
        # excluding _id because it's not JSON serializable
        data = list(collection.find({}, {"_id": 0}))
        return jsonify(data), 200

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
