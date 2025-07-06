# Start from the official Stormpy image
FROM movesrwth/stormpy:stable

# Install necessary dependencies for Flask
RUN apt-get update && apt-get install -y python3-pip
RUN pip3 install flask flask-cors
RUN pip install --no-cache-dir openai

# Set working directory inside the container
WORKDIR /opt

#COPY tulip-control /opt/tulip-control
#RUN python3 -m pip install -e /opt/tulip-control

# Copy the Flask app into the container
WORKDIR /app
COPY flask/ /app/ 

# Expose Flask app port (5000)
EXPOSE 5000

# Run Flask app when the container starts
#CMD ["python3", "app.py"]

CMD ["bash"]
