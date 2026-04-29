MemoryMate

MemoryMate is a personal AI assistant that remembers previous conversations and gives smarter responses using stored memory. It is designed to provide a personalized chat experience by retrieving past discussions and using them as context. Unlike regular chatbots, it helps users continue conversations naturally without repeating old information.

Project Structure:

memorymate/
│
├── app.py
│   Main Flask application with routes and API endpoints
│
├── memory_engine.py
│   Handles memory retrieval, context creation, and AI responses
│
├── db.py
│   SQLite database setup and schema management
│
├── config.py
│   API keys and model configuration
│
├── templates/
│   │
│   ├── chat.html
│   │   Main chat interface
│   │
│   ├── login.html
│   │   Login page
│   │
│   └── register.html
│       Registration page
│
├── memorymate.db
│   SQLite database file
│
├── requirements.txt
│   Python dependencies
│
├── .gitignore
│   Git ignore rules
│
└── README.md

Tech Stack:

Python
Flask
SQLite
HTML
CSS
JavaScript
Groq API
LLaMA Model
