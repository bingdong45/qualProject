# Use Node.js image to build and run the React app
FROM node:18

# Set working directory inside the container
WORKDIR /app

COPY . .

RUN cd open-vp/apps/example && npm install && npm run build
RUN cd my-react-app && npm install ../open-vp/apps/example && npm install
WORKDIR /app/my-react-app

# Copy package.json and install dependencies
# COPY package.json package-lock.json ./
# RUN npm install

# Copy the entire React app into the container
# COPY . .

ENV CHOKIDAR_USEPOLLING=true

# Expose the React development port
EXPOSE 3000

# Run React app
# CMD ["npm", "start"]
CMD ["bash"]
