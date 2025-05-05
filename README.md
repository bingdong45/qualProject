

```bash
cd my-react-app
sudo docker build -t react-frontend .
sudo docker run --rm -it  -v $(pwd):/app -p 3000:3000 --net=host react-frontend 
# Now you should be in your container
npm start
```


```bash
cd stormpy_server
sudo docker build -t react-backend .
sudo docker run --rm -it  -v $(pwd):/app -p 5000:5000 --net=host react-backend 
# Now you should be in your container
python app.py
```