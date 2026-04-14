import re
import json
import uuid
import random
from pathlib import Path
from datetime import datetime
import chromadb
from pymongo import MongoClient
from flask import Flask, request, jsonify
from flask_cors import CORS
from groq import Groq

# ========== FLASK SETUP ==========
app = Flask(__name__)
CORS(app)

# ========== DATABASE SETUP ==========
# MongoDB
mongo_client = MongoClient("mongodb://localhost:27017/")
db = mongo_client["learnify"]
chats_collection = db["chats"]
sessions_collection = db["sessions"]

# ChromaDB - Persistent storage
chroma_client = chromadb.PersistentClient(path="./chroma_db")
collection = chroma_client.get_or_create_collection("course_topics")

# ========== GROQ CONFIG ==========
GROQ_API_KEY = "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"
groq_client = Groq(api_key=GROQ_API_KEY)
GROQ_MODEL = "llama-3.1-8b-instant"

# ========== COURSE EXTRACTION ==========
def extract_course_data(text):
    """Extract course information from course outline text"""
    data = {
        "course_name": "",
        "credit_hours": "",
        "prerequisites": "",
        "weekly_topics": []
    }
    
    course_match = re.search(r'([A-Z]{2,4}-\d{3})\s+(.+?)(?:\n|\*\*|Credit)', text, re.IGNORECASE)
    if course_match:
        data["course_name"] = f"{course_match.group(1)} {course_match.group(2)}".strip()
    
    credit_match = re.search(r'(?:Credit\s+Hours?)[:\s*]+(\d+(?:\(\d+-\d+\))?)', text, re.IGNORECASE)
    if credit_match:
        data["credit_hours"] = credit_match.group(1)
    else:
        credit_match2 = re.search(r'\*\*(\d+\(\d+-\d+\))\*\*', text)
        if credit_match2:
            data["credit_hours"] = credit_match2.group(1)
    
    prereq_match = re.search(r'Prerequisites?[:\s*]+(.+?)(?:\n|Teacher|Office|\*\*)', text, re.IGNORECASE)
    if prereq_match:
        data["prerequisites"] = prereq_match.group(1).strip()
    
    week_pattern = r'Week\s+(\d+)\s+(.+?)(?=Week\s+\d+|\*\*Mid|\*\*Final|$)'
    weeks = re.findall(week_pattern, text, re.IGNORECASE | re.DOTALL)
    
    for week_num, content in weeks:
        topics = re.sub(r'\s+', ' ', content).strip()
        topics = re.sub(r'\*\*', '', topics)
        topics = topics.split('Lect-I')[-1] if 'Lect-I' in topics else topics
        topics = topics.split('L ect-I')[-1] if 'L ect-I' in topics else topics
        topics = topics.split('Le ct-II')[0] if 'Le ct-II' in topics else topics
        topics = topics[:300] if len(topics) > 300 else topics
        
        data["weekly_topics"].append({
            "week": int(week_num),
            "topics": topics.strip()
        })
    
    return data

def read_docx(file_path):
    """Read text from a .docx file"""
    try:
        from docx import Document
        doc = Document(file_path)
        full_text = []
        for para in doc.paragraphs:
            full_text.append(para.text)
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    full_text.append(cell.text)
        return '\n'.join(full_text)
    except ImportError:
        print("\nError: python-docx library not installed!")
        print("Please install it using: pip install python-docx\n")
        exit(1)

# ========== INTENT DETECTION ==========
def detect_intent(message):
    """Classify user intent to prevent unnecessary RAG queries"""
    msg_lower = message.lower().strip()
    
    # Greetings (no RAG needed)
    greetings = ['hi', 'hello', 'salam', 'assalam', 'kesa hai', 'kya hal', 
                 'how are you', 'sup', 'hey', 'kese ho', 'kaise ho']
    if any(greet in msg_lower for greet in greetings):
        return "greeting"
    
    # Farewells
    farewells = ['bye', 'goodbye', 'khuda hafiz', 'allah hafiz', 'see you', 'good night']
    if any(fare in msg_lower for fare in farewells):
        return "farewell"
    
    # Acknowledgments
    acks = ['thanks', 'thank you', 'shukriya', 'ok', 'okay', 'acha', 'theek hai', 
            'got it', 'samajh gaya', 'samajh gayi']
    if any(ack in msg_lower for ack in acks):
        return "acknowledgment"
    
    # Academic question indicators
    question_words = ['kya', 'kese', 'kaise', 'explain', 'bta', 'batao', 'batayen', 
                      'what', 'how', 'why', 'define', 'samjhao', 'topics', 'topic',
                      'code', 'algorithm', 'course', 'week', 'lecture']
    if any(qw in msg_lower for qw in question_words):
        return "question"
    
    # Default: treat as question if unsure (safer for academic bot)
    return "question"

def handle_casual_conversation(message, intent):
    """Handle greetings and casual talk without RAG"""
    
    responses = {
        "greeting": [
            "Bilkul theek hoon jani! Tum batao, kya help chahiye?",
            "Sab acha hai yaar! Aaj kya parhna hai?",
            "Assalam o Alaikum! Main theek hoon, tumhe kis topic mein help chahiye?",
            "Hello jani! Koi sawaal hai course ke baare mein?"
        ],
        "farewell": [
            "Allah hafiz jani! Agar koi sawal ho to pooch lena.",
            "Khuda hafiz yaar! Happy learning!",
            "Bye! Phir milte hain jab zarurat ho.",
            "Take care jani! Kabhi bhi help chahiye to aana."
        ],
        "acknowledgment": [
            "Welcome jani! Koi aur sawal?",
            "No problem yaar! Aur kuch help chahiye?",
            "Shukriya! Koi doubt hai to batao.",
            "Theek hai! Aur kuch poochna hai?"
        ]
    }
    
    return random.choice(responses.get(intent, ["Theek hai jani!"]))

def detect_subject_from_text(text):
    """Intelligently detect which subject user is talking about"""
    text_lower = text.lower()
    
    # Algorithm keywords
    algo_keywords = ['algo', 'algorithm', 'sorting', 'asymptotic', 'recursion', 'dynamic programming', 
                     'greedy', 'graph', 'heap', 'complexity', 'big-o', 'merge sort', 'quick sort',
                     'csc-201', 'csc 201', 'data structure']
    
    # Marketing keywords  
    marketing_keywords = ['marketing', 'customer', 'brand', 'product', 'promotion', 'price', 
                          'distribution', 'mgt-351', 'mgt 351', 'sales', 'advertising']
    
    algo_score = sum(1 for keyword in algo_keywords if keyword in text_lower)
    marketing_score = sum(1 for keyword in marketing_keywords if keyword in text_lower)
    
    if algo_score > marketing_score:
        return "CSC-201"
    elif marketing_score > algo_score:
        return "MGT-351"
    return None

def process_course_files():
    """Extract data from all course files and store in ChromaDB"""
    files_folder = Path("files")
    
    if not files_folder.exists():
        print(f"Error: 'files' folder not found!")
        return None
    
    files = list(files_folder.glob("*.txt")) + list(files_folder.glob("*.docx"))
    
    if not files:
        print("No .txt or .docx files found in 'files' folder!")
        return None
    
    print(f"Found {len(files)} file(s) in 'files' folder\n")
    print("="*80)
    
    all_courses = []
    
    for file_path in files:
        print(f"\nProcessing: {file_path.name}")
        print("-"*80)
        
        try:
            if file_path.suffix.lower() == '.docx':
                course_text = read_docx(file_path)
            else:
                with open(file_path, 'r', encoding='utf-8') as f:
                    course_text = f.read()
            
            result = extract_course_data(course_text)
            all_courses.append(result)
            
            # Extract course code for filtering
            course_code = result["course_name"].split()[0] if result["course_name"] else "UNKNOWN"
            
            # Store in ChromaDB with course code metadata
            for week in result["weekly_topics"]:
                doc_id = f"{course_code}_week_{week['week']}"
                
                try:
                    existing = collection.get(ids=[doc_id])
                    if not existing['ids']:
                        collection.add(
                            documents=[week["topics"]],
                            metadatas=[{
                                "course": result["course_name"], 
                                "course_code": course_code,
                                "week": week["week"]
                            }],
                            ids=[doc_id]
                        )
                except:
                    collection.add(
                        documents=[week["topics"]],
                        metadatas=[{
                            "course": result["course_name"],
                            "course_code": course_code, 
                            "week": week["week"]
                        }],
                        ids=[doc_id]
                    )
            
            print(json.dumps(result, indent=2, ensure_ascii=False))
            print("\n" + "="*80)
            
        except Exception as e:
            print(f"Error processing {file_path.name}: {e}")
            print("="*80)
    
    # Save courses info
    with open('courses.json', 'w', encoding='utf-8') as f:
        json.dump(all_courses, f, indent=2, ensure_ascii=False)
    
    print(f"\n✓ Total courses loaded: {len(all_courses)}")
    print(f"✓ ChromaDB indexed: {collection.count()} topics")
    
    return all_courses

# ========== CONVERSATION MANAGEMENT ==========
def get_or_create_session(session_id):
    """Get existing session or create new one"""
    session = sessions_collection.find_one({"session_id": session_id})
    
    if not session:
        session = {
            "session_id": session_id,
            "created_at": datetime.now(),
            "messages": [],
            "context": {
                "current_subject": None,
                "topics_discussed": []
            }
        }
        sessions_collection.insert_one(session)
    
    return session

def update_session_context(session_id, user_message, assistant_reply, detected_subject):
    """Update session with new message and context"""
    sessions_collection.update_one(
        {"session_id": session_id},
        {
            "$push": {
                "messages": {
                    "$each": [
                        {"role": "user", "content": user_message, "timestamp": datetime.now()},
                        {"role": "assistant", "content": assistant_reply, "timestamp": datetime.now()}
                    ]
                }
            },
            "$set": {
                "context.current_subject": detected_subject,
                "updated_at": datetime.now()
            }
        }
    )

def get_conversation_history(session_id, last_n=5):
    """Get last N messages from conversation"""
    session = sessions_collection.find_one({"session_id": session_id})
    if session and "messages" in session:
        return session["messages"][-last_n:]
    return []

# ========== INTELLIGENT CHAT ==========
SYSTEM_PROMPT = """You are Learnify, an intelligent AI tutor for university students in Pakistan. 

**LANGUAGE RULES (CRITICAL):**
- reply in the language that the student uses in their question (if they use Roman Urdu, reply in Roman Urdu; if they use English, reply in English)
- ALWAYS use Roman Urdu (Urdu written in English) mixed with English
- NEVER use Hindi words or Devanagari script
- Use Pakistani Urdu expressions: "jani", "yaar", "bhai", "acha", "theek hai"
- Examples: "Bilkul theek hai jani", "Samajh gaya yaar", "Acha to ye topic..."

**PERSONALITY:**
- Friendly, patient, and encouraging like a senior student helping juniors
- Use casual tone: "dekho jani", "simple hai yaar", "tension na lo"
- Give step-by-step explanations
- Use examples from Pakistani context when relevant

**RESPONSE RULES:**
1. **For greetings/casual talk:** Keep it short, friendly, and ask what they need help with
2. **For academic questions:** Use clear headings, bullet points, and detailed explanations
3. **For topic explanations:** Explain thoroughly with examples from course content
4. **For vague questions:** Ask clarifying questions to understand what they need

**CRITICAL:**
- If NO course content is provided in context, do NOT make up topics
- Only explain topics that are explicitly mentioned in the course materials
- Don't assume the user is asking about a specific subject unless clearly indicated
- Greetings like "kesa hai" should get friendly responses, NOT academic lectures"""

def chat_with_context(user_message, session_id):
    """Main chat function with conversation memory and intelligent context"""
    
    # Get or create session
    session = get_or_create_session(session_id)
    history = get_conversation_history(session_id, last_n=6)
    
    # ✅ FIXED: Detect intent FIRST
    intent = detect_intent(user_message)
    
    # ✅ FIXED: Skip RAG for non-academic intents
    if intent in ["greeting", "farewell", "acknowledgment"]:
        assistant_reply = handle_casual_conversation(user_message, intent)
        
        # Still save to session for continuity
        update_session_context(session_id, user_message, assistant_reply, None)
        chats_collection.insert_one({
            "session_id": session_id,
            "user_message": user_message,
            "assistant_reply": assistant_reply,
            "detected_subject": None,
            "intent": intent,
            "timestamp": datetime.now()
        })
        
        print(f"[INTENT: {intent}] No RAG needed")
        return assistant_reply
    
    # Only proceed with RAG for academic questions
    recent_context = " ".join([msg["content"] for msg in history[-3:]])
    full_context = f"{recent_context} {user_message}"
    detected_subject = detect_subject_from_text(full_context)
    
    if not detected_subject and session.get("context", {}).get("current_subject"):
        detected_subject = session["context"]["current_subject"]
    
    # Build conversation history for LLM
    conversation_str = ""
    if history:
        conversation_str = "**Previous conversation:**\n"
        for msg in history[-4:]:
            role = "Student" if msg["role"] == "user" else "Learnify"
            conversation_str += f"{role}: {msg['content']}\n"
        conversation_str += "\n"
    
    # FIXED: Only query RAG for academic questions
    rag_context = ""
    
    # Only RAG if subject detected OR question intent
    if detected_subject or intent == "question":
        where_filter = {"course_code": detected_subject} if detected_subject else None
        
        try:
            results = collection.query(
                query_texts=[user_message],
                n_results=5,
                where=where_filter
            )
            
            if results['documents'] and results['documents'][0]:
                rag_context = "**Relevant course topics:**\n"
                for i, doc in enumerate(results['documents'][0]):
                    metadata = results['metadatas'][0][i]
                    rag_context += f"\n{metadata['course']} - Week {metadata['week']}:\n{doc}\n"
        except Exception as e:
            print(f"ChromaDB query error: {e}")
    
    # Build enhanced prompt
    enhanced_context = SYSTEM_PROMPT
    
    if conversation_str:
        enhanced_context += f"\n\n{conversation_str}"
    
    if detected_subject:
        enhanced_context += f"\n**Current subject focus:** {detected_subject}\n"
    
    # ✅ FIXED: Only add RAG context if it exists
    if rag_context:
        enhanced_context += f"\n{rag_context}\n"
    else:
        enhanced_context += "\n**Note:** No specific course content found for this query. Answer based on general knowledge if appropriate.\n"
    
    enhanced_context += f"\n**Student's current question:** {user_message}\n\n"
    enhanced_context += "**Instructions:** Answer in Roman Urdu + English mix. Be specific and helpful. Reference the course topics if relevant."
    
    # Debug logging
    print(f"[INTENT: {intent}] [SUBJECT: {detected_subject}] [RAG: {bool(rag_context)}]")
    
    # Call Groq LLM
    try:
        chat_completion = groq_client.chat.completions.create(
            messages=[
                {"role": "system", "content": enhanced_context},
                {"role": "user", "content": user_message}
            ],
            model=GROQ_MODEL,
            temperature=0.7,
            max_tokens=2000
        )
        
        assistant_reply = chat_completion.choices[0].message.content
        
        # Update session with new context
        update_session_context(session_id, user_message, assistant_reply, detected_subject)
        
        # Also save to chats collection for history
        chats_collection.insert_one({
            "session_id": session_id,
            "user_message": user_message,
            "assistant_reply": assistant_reply,
            "detected_subject": detected_subject,
            "intent": intent,
            "timestamp": datetime.now()
        })
        
        return assistant_reply
        
    except Exception as e:
        return f"Error: {str(e)}"

# ========== FLASK ROUTES ==========
@app.route('/chat', methods=['POST'])
def chat():
    """Main chat endpoint"""
    data = request.json
    user_message = data.get('question', '')
    session_id = data.get('session_id', str(uuid.uuid4()))
    
    if not user_message:
        return jsonify({"error": "No question provided"}), 400
    
    response = chat_with_context(user_message, session_id)
    
    return jsonify({
        "answer": response,
        "session_id": session_id
    })

@app.route('/new-chat', methods=['POST'])
def new_chat():
    """Create a new chat session"""
    session_id = str(uuid.uuid4())
    get_or_create_session(session_id)
    return jsonify({"session_id": session_id})

@app.route('/chat-history/<session_id>', methods=['GET'])
def get_chat_history(session_id):
    """Get full chat history for a session"""
    session = sessions_collection.find_one({"session_id": session_id})
    if not session:
        return jsonify({"error": "Session not found"}), 404
    
    messages = session.get("messages", [])
    for msg in messages:
        msg["timestamp"] = msg["timestamp"].isoformat()
    
    return jsonify({"messages": messages})

@app.route('/sessions', methods=['GET'])
def get_sessions():
    """Get all chat sessions"""
    sessions = list(sessions_collection.find({}, {"_id": 0}).sort("created_at", -1))
    
    for session in sessions:
        session["created_at"] = session["created_at"].isoformat()
        if "updated_at" in session:
            session["updated_at"] = session["updated_at"].isoformat()
    
    return jsonify({"sessions": sessions})

@app.route('/delete-chat/<session_id>', methods=['DELETE'])
def delete_chat(session_id):
    """Delete a chat session"""
    result = sessions_collection.delete_one({"session_id": session_id})
    if result.deleted_count > 0:
        return jsonify({"message": "Chat deleted successfully"})
    return jsonify({"error": "Session not found"}), 404

@app.route('/health', methods=['GET'])
def health():
    """Health check"""
    return jsonify({
        "status": "ok",
        "chroma_count": collection.count(),
        "active_sessions": sessions_collection.count_documents({})
    })

# ========== MAIN ==========
if __name__ == "__main__":
    print("="*80)
    print("LEARNIFY INTELLIGENT BACKEND - PRODUCTION READY")
    print("="*80)
    print("\nStep 1: Processing course files...")
    courses = process_course_files()
    
    if courses:
        print("\n" + "="*80)
        print("Step 2: Starting Flask Server")
        print("="*80)
        print("\n✓ Server: http://localhost:5000")
        print("✓ MongoDB: Connected")
        print("✓ ChromaDB: Loaded")
        print("✓ Groq LLM: Ready")
        print("✓ Intent Detection: Active")
        print("\nLearnify is ready! 🚀\n")
        
        app.run(debug=False, use_reloader=False, host='0.0.0.0', port=5000)
    else:
        print("\n❌ Failed to load courses. Check 'files' folder.")