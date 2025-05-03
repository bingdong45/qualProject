from flask import Flask, request, jsonify
import stormpy 
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

@app.route('/ping', methods=['GET'])
def ping():
    return jsonify(message="Flask received your request!")

@app.route('/send-text', methods=['POST'])
def receive_text():
    data = request.get_json()
    print("received from react: ", data)
    user_text = data.get("text", "")
    return jsonify(response=f"Flask got: '{user_text}'")

@app.route('/version', methods = ['GET'])
def get_version():
        return jsonify(stormpy.__version__)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)