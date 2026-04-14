// App.js
import React, { useState, useRef, useEffect } from 'react';
import './App.css';

// Simple markdown-like text formatter
const formatMessage = (text) => {
  if (!text) return '';
  
  // Split by code blocks first
  const parts = text.split(/(```[\s\S]*?```)/g);
  
  return parts.map((part, index) => {
    // Code block
    if (part.startsWith('```')) {
      const lines = part.split('\n');
      const language = lines[0].replace('```', '').trim();
      const code = lines.slice(1, -1).join('\n');
      
      return (
        <div key={index} className="code-block">
          {language && <div className="code-lang">{language}</div>}
          <pre><code>{code}</code></pre>
        </div>
      );
    }
    
    // Regular text with formatting
    const formatted = part
      .split('\n')
      .map((line, i) => {
        // Headings
        if (line.startsWith('# ')) {
          return <h1 key={i}>{line.substring(2)}</h1>;
        }
        if (line.startsWith('## ')) {
          return <h2 key={i}>{line.substring(3)}</h2>;
        }
        if (line.startsWith('### ')) {
          return <h3 key={i}>{line.substring(4)}</h3>;
        }
        if (line.startsWith('#### ')) {
          return <h4 key={i}>{line.substring(5)}</h4>;
        }
        
        // Horizontal rule
        if (line.match(/^={3,}$/)) {
          return <hr key={i} />;
        }
        if (line.match(/^-{3,}$/)) {
          return <hr key={i} className="light-hr" />;
        }
        
        // Lists
        if (line.match(/^\*\s+/) || line.match(/^-\s+/)) {
          return <li key={i}>{line.substring(2)}</li>;
        }
        if (line.match(/^\d+\.\s+/)) {
          return <li key={i}>{line.replace(/^\d+\.\s+/, '')}</li>;
        }
        
        // Inline code
        const withInlineCode = line.replace(/`([^`]+)`/g, '<code>$1</code>');
        
        // Bold
        const withBold = withInlineCode.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
        
        // Empty line
        if (!line.trim()) {
          return <br key={i} />;
        }
        
        return <p key={i} dangerouslySetInnerHTML={{__html: withBold}} />;
      });
    
    return <div key={index}>{formatted}</div>;
  });
};

function App() {
  const [messages, setMessages] = useState([]);
  const [inputText, setInputText] = useState('');
  const [isTyping, setIsTyping] = useState(false);
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [sessionId, setSessionId] = useState(null);
  const [chatSessions, setChatSessions] = useState([]);
  const [currentChatTitle, setCurrentChatTitle] = useState('New Chat');
  const [showCopyToast, setShowCopyToast] = useState(false);
  
  const chatEndRef = useRef(null);
  const isSendingRef = useRef(false);
  const textareaRef = useRef(null);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isTyping]);

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = textareaRef.current.scrollHeight + 'px';
    }
  }, [inputText]);

  useEffect(() => {
    loadChatSessions();
    createNewChat();
  }, []);

  const generateChatTitle = (message) => {
    const words = message.split(' ').slice(0, 5).join(' ');
    return words.length > 30 ? words.substring(0, 30) + '...' : words;
  };

  const createNewChat = async () => {
    try {
      const response = await fetch('http://localhost:5000/new-chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        }
      });

      const data = await response.json();
      
      if (response.ok) {
        setSessionId(data.session_id);
        setMessages([]);
        setCurrentChatTitle('New Chat');
        await loadChatSessions();
      }
    } catch (error) {
      console.error('Error creating new chat:', error);
    }
  };

  const loadChatSessions = async () => {
    try {
      const response = await fetch('http://localhost:5000/sessions');
      const data = await response.json();
      
      if (response.ok) {
        setChatSessions(data.sessions || []);
      }
    } catch (error) {
      console.error('Error loading sessions:', error);
    }
  };

  const loadChatSession = async (session_id) => {
    try {
      const response = await fetch(`http://localhost:5000/chat-history/${session_id}`);
      const data = await response.json();
      
      if (response.ok) {
        const loadedMessages = data.messages.map(msg => ({
          role: msg.role,
          content: msg.content,
          timestamp: new Date(msg.timestamp)
        }));
        
        setMessages(loadedMessages);
        setSessionId(session_id);
        
        const firstUserMsg = loadedMessages.find(m => m.role === 'user');
        if (firstUserMsg) {
          setCurrentChatTitle(generateChatTitle(firstUserMsg.content));
        }
        
        setIsSidebarOpen(false);
      }
    } catch (error) {
      console.error('Error loading chat session:', error);
    }
  };

  const deleteChat = async (session_id, e) => {
    e.stopPropagation();
    
    if (!window.confirm('Are you sure you want to delete this chat?')) return;
    
    try {
      const response = await fetch(`http://localhost:5000/delete-chat/${session_id}`, {
        method: 'DELETE'
      });

      if (response.ok) {
        if (session_id === sessionId) {
          await createNewChat();
        }
        await loadChatSessions();
      }
    } catch (error) {
      console.error('Error deleting chat:', error);
    }
  };

  const sendMessage = async () => {
    if (!inputText.trim() || isSendingRef.current || !sessionId) return;
    
    isSendingRef.current = true;
    const userMessage = {
      role: 'user',
      content: inputText,
      timestamp: new Date()
    };
    
    if (messages.length === 0) {
      setCurrentChatTitle(generateChatTitle(inputText));
    }
    
    setMessages(prev => [...prev, userMessage]);
    const currentInput = inputText;
    setInputText('');
    setIsTyping(true);

    try {
      const response = await fetch('http://localhost:5000/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ 
          question: currentInput,
          session_id: sessionId 
        }),
      });

      const data = await response.json();
      
      if (response.ok) {
        setMessages(prev => [...prev, {
          role: 'assistant',
          content: data.answer || 'No response received.',
          timestamp: new Date()
        }]);
        
        await loadChatSessions();
      } else {
        throw new Error(data.error || 'Failed to get response');
      }
      
    } catch (error) {
      console.error('Error:', error);
      setMessages(prev => [...prev, {
        role: 'assistant',
        content: "I'm having trouble connecting to the server. Please make sure the backend is running on http://localhost:5000",
        timestamp: new Date()
      }]);
    }

    setIsTyping(false);
    isSendingRef.current = false;
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  const toggleSidebar = () => {
    setIsSidebarOpen(prev => !prev);
  };

  const copyMessage = (content) => {
    navigator.clipboard.writeText(content).then(() => {
      setShowCopyToast(true);
      setTimeout(() => setShowCopyToast(false), 2000);
    });
  };

  const editMessage = (index) => {
    const message = messages[index];
    if (message.role === 'user') {
      setInputText(message.content);
    }
  };

  const formatDate = (dateString) => {
    const date = new Date(dateString);
    const now = new Date();
    const diffTime = Math.abs(now - date);
    const diffDays = Math.floor(diffTime / (1000 * 60 * 60 * 24));
    
    if (diffDays === 0) return 'Today';
    if (diffDays === 1) return 'Yesterday';
    if (diffDays < 7) return `${diffDays} days ago`;
    return date.toLocaleDateString();
  };

  const getSessionTitle = (session) => {
    if (session.messages && session.messages.length > 0) {
      const firstUserMsg = session.messages.find(m => m.role === 'user');
      if (firstUserMsg) {
        return generateChatTitle(firstUserMsg.content);
      }
    }
    return 'New Chat';
  };

  return (
    <div className="app">
      {showCopyToast && (
        <div className="copy-toast">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <polyline points="20 6 9 17 4 12"/>
          </svg>
          Copied to clipboard!
        </div>
      )}
      
      <div className={`sidebar ${isSidebarOpen ? 'sidebar-open' : ''}`}>
        <div className="sidebar-header">
          <h3>Learnify</h3>
          <button className="new-chat-btn-sidebar" onClick={createNewChat} title="New Chat">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M12 5v14m-7-7h14"/>
            </svg>
          </button>
        </div>
        
        <div className="sidebar-content">
          <div className="sidebar-section">
            <h4>Chat History</h4>
            <div className="chat-list">
              {chatSessions.length === 0 ? (
                <p className="empty-chats">No chat history yet</p>
              ) : (
                chatSessions.map((session) => (
                  <div 
                    key={session.session_id} 
                    className={`chat-item ${session.session_id === sessionId ? 'active' : ''}`}
                    onClick={() => loadChatSession(session.session_id)}
                  >
                    <div className="chat-item-content">
                      <div className="chat-item-title">
                        {getSessionTitle(session)}
                      </div>
                      <div className="chat-item-date">
                        {formatDate(session.created_at)}
                      </div>
                    </div>
                    <button 
                      className="delete-chat-btn"
                      onClick={(e) => deleteChat(session.session_id, e)}
                      title="Delete chat"
                    >
                      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d="M3 6h18M19 6v14a2 2 0 01-2 2H7a2 2 0 01-2-2V6m3 0V4a2 2 0 012-2h4a2 2 0 012 2v2"/>
                      </svg>
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>

      {isSidebarOpen && <div className="overlay" onClick={toggleSidebar}></div>}

      <div className="main-container">
        <header className="header">
          <button className="icon-btn hamburger" onClick={toggleSidebar} aria-label="Menu">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <line x1="3" y1="12" x2="21" y2="12"/>
              <line x1="3" y1="6" x2="21" y2="6"/>
              <line x1="3" y1="18" x2="21" y2="18"/>
            </svg>
          </button>
          
          <div className="header-title">
            <h1>Learnify</h1>
            <span className="header-subtitle">{currentChatTitle}</span>
          </div>
          
          <div style={{width: '44px'}}></div>
        </header>

        <div className="chat-area">
          {messages.length === 0 ? (
            <div className="empty-state">
              <div className="empty-icon">
                <svg width="64" height="64" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
                  <path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/>
                </svg>
              </div>
              <h2>Hi!I am Learnify</h2>
              <p>Your University Buddy.</p>
              <p className="subtitle">Ask me anything about any topic</p>
            </div>
          ) : (
            <div className="messages-container">
              {messages.map((message, index) => (
                <div key={index} className={`message-row ${message.role}`}>
                  <div className="message-avatar">
                    {message.role === 'user' ? (
                      <svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor">
                        <circle cx="12" cy="8" r="4"/>
                        <path d="M4 20c0-4 3.6-7 8-7s8 3 8 7"/>
                      </svg>
                    ) : (
                      <svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor">
                        <path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/>
                      </svg>
                    )}
                  </div>
                  <div className="message-content">
                    <div className="message-header">
                      <div className="message-role">{message.role === 'user' ? 'You' : 'Learnify'}</div>
                      <div className="message-actions">
                        <button 
                          className="action-btn" 
                          onClick={() => copyMessage(message.content)}
                          title="Copy"
                        >
                          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>
                            <path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"/>
                          </svg>
                        </button>
                        {message.role === 'user' && (
                          <button 
                            className="action-btn" 
                            onClick={() => editMessage(index)}
                            title="Edit"
                          >
                            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                              <path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7"/>
                              <path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z"/>
                            </svg>
                          </button>
                        )}
                      </div>
                    </div>
                    <div className="message-text">
                      {message.role === 'assistant' ? formatMessage(message.content) : message.content}
                    </div>
                  </div>
                </div>
              ))}
              
              {isTyping && (
                <div className="message-row assistant">
                  <div className="message-avatar">
                    <svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor">
                      <path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/>
                    </svg>
                  </div>
                  <div className="message-content">
                    <div className="message-role">Learnify</div>
                    <div className="typing-indicator">
                      <span></span>
                      <span></span>
                      <span></span>
                    </div>
                  </div>
                </div>
              )}
              
              <div ref={chatEndRef} />
            </div>
          )}
        </div>

        <div className="input-area">
          <div className="input-container">
            <textarea
              ref={textareaRef}
              className="message-input"
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask me anything..."
              rows="1"
            />
            <button 
              className="send-btn" 
              onClick={sendMessage}
              disabled={!inputText.trim() || !sessionId}
            >
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/>
              </svg>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

export default App;