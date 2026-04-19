# Customer Support Memory Agent

A web-based customer support application with memory features to enhance user interactions and support efficiency.

## Features

- User authentication (login/signup)
- Landing page
- Support interface
- Memory-based conversation tracking

## Setup Instructions

1. **Clone the repository:**
   ```bash
   git clone <your-repo-url>
   cd Customer_Support_Memory_Agent
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Set up environment variables:**
   Copy `.env.example` to `.env` and fill in your API keys:
   - Get a Groq API key from [console.groq.com](https://console.groq.com)
   - Get a Hindsight API key from [hindsight.ai](https://hindsight.ai)
   ```bash
   cp .env.example .env
   # Edit .env with your keys
   ```

4. **Run the application:**
   ```bash
   python -m uvicorn Customer_Support_Memory_Agent.main:app --reload --host 127.0.0.1 --port 8000
   ```

5. **Open your browser and navigate to:**
   ```
   http://127.0.0.1:8000/chat
   ```

6. **Open the admin dashboard:**
   ```
   http://127.0.0.1:8000/dashboard
   ```

## Project Structure

- `main.py`: Backend server (FastAPI application)
- `requirements.txt`: Python dependencies
- `index.html`: Main support interface
- `dashboard.html`: Admin dashboard interface
- `landing.html`: Landing page
- `login.html`: Login page
- `signup.html`: Signup page
- `script.js`: Frontend chat logic
- `dashboard.js`: Admin dashboard logic

## Contributing

Feel free to submit issues and pull requests.

## License

[Add your license here]