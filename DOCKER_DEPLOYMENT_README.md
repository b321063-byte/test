# Legal AI Drafter Backend - Docker Deployment

This guide explains how to deploy the Legal AI Drafter Backend using Docker.

## Prerequisites

- Docker installed on your system
- Docker Compose installed (usually comes with Docker Desktop)

## Quick Start

1. **Clone the repository** (if not already done):

   ```bash
   git clone <repository-url>
   cd legal-ai-drafter-backend
   ```

2. **Ensure .env file is present**:
   - Copy your `.env` file to the root directory
   - Make sure all required environment variables are set

3. **Build and run with Docker Compose**:

   ```bash
   docker-compose up --build
   ```

   This will:
   - Build the Docker image
   - Start the container
   - Expose the app on http://localhost:8000

4. **Access the application**:
   - Open your browser and go to http://localhost:8000
   - Or use API tools to interact with the endpoints

## Manual Docker Commands

If you prefer to use Docker directly:

1. **Build the image**:

   ```bash
   docker build -t legal-ai-drafter-backend .
   ```

2. **Run the container**:
   ```bash
   docker run -p 8000:8000 --env-file .env legal-ai-drafter-backend
   ```

## Environment Variables

Make sure your `.env` file contains all necessary environment variables for:

- Database connections
- Azure services
- Redis
- API keys
- Other configurations

## Production Deployment

For production:

- Remove the volume mount from docker-compose.yml
- Use a proper reverse proxy (nginx, etc.)
- Set up proper logging and monitoring
- Use environment-specific .env files

## Troubleshooting

- Check container logs: `docker-compose logs`
- Ensure all required services (DB, Redis, etc.) are running
- Verify environment variables are correctly set
