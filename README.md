### 6/19 - Seeing Real-time React changes in Flask while connected to Docker (for stormpy) and TULIP

#### Building the Container - don't build unless major change (`stormpy_flask` is the name of the container)
Run this in the ``stormpy_container`` folder. If confused, remember that this has to be done in the same level as the ``Dockerfile``.
```bash
sudo docker build -f Dockerfile -t stormpy-flask .
```

#### Running the Container
First go to ``CoFrame`` folder and run ``yarn start:web`` and click localhost link. This will pop open the UI.
Then in a different terminal, run the following:
```bash
docker run \
  --rm -it \
  -p 5000:5000 \
  -v "$PWD/flask/model-checking-test:/app/model-checking-test" \
  -v "$PWD/flask:/app" \
  --entrypoint bash \
  stormpy-flask
```
Because Flask has to access Docker, make sure that in the main function call at the bottom of ``app.py``, the host is "0.0.0.0".
```bash
if __name__ == "__main__":
    # app.run(port=5000) <-uncomment this when you are only using Flask-React
    app.run(host="0.0.0.0", port=5000, debug=True)
```
Then, bash will start and here you can run ``python app.py``. Make changes in the CoFrame UI in the localhost website(?) and observe print statements in the bash terminal. There you go!


#### OLD
```bash
cd my-react-app
sudo docker build -t react-frontend .
sudo docker run --rm -it  -v $(pwd):/app -p 3000:3000  react-frontend 
# Now you should be in your container
npm start
```

Run these in another terminal on your local machine!
```bash
cd stormpy_server
sudo docker build -t react-backend .
sudo docker run --rm -it  -v $(pwd):/app -p 5000:5000 react-backend 
# Now you should be in your container
python app.py
```