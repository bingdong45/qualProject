# Start from the official Stormpy image
FROM movesrwth/stormpy:stable

# Install necessary dependencies for Flask
RUN apt-get update && apt-get install -y python3-pip
RUN pip3 install flask flask-cors

# Set working directory inside the container
WORKDIR /app

# Copy the Flask app into the container
COPY app.py .

# Expose Flask app port (5000)
EXPOSE 5000

# Run Flask app when the container starts
# CMD ["python3", "app.py"]

CMD ["bash"]
