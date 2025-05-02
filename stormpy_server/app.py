from flask import Flask, request, jsonify
import stormpy  # Import stormpy if needed

app = Flask(__name__)

# @app.route('/process', methods=['POST'])
# def process_data():
#     input_data = request.get_json()['data']
    
#     # Process input_data or pass it to Stormpy
#     result = some_function_that_calls_stormpy(input_data)
    
#     # Send result back to React
#     return jsonify(result)

@app.route('/version', methods = ['GET'])
def get_version():
        return jsonify(stormpy.__version__)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)