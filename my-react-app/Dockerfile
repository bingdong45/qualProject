# Use Node.js image to build and run the React app
FROM node:14

# Set working directory inside the container
WORKDIR /app

# Copy package.json and install dependencies
COPY package.json ./
RUN npm install

# Copy the entire React app into the container
COPY . .

# Expose the React development port
EXPOSE 3000

# Run React app
CMD ["npm", "start"]
