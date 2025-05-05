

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