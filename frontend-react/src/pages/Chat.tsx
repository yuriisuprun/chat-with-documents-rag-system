import { useState, useRef, useEffect } from 'react'
import { apiClient, ChatMessage, Document } from '../services/api'
import './Chat.css'

export default function Chat() {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [documents, setDocuments] = useState<Document[]>([])
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([])
  const [expandedSources, setExpandedSources] = useState<Set<string>>(new Set())
  const messagesEndRef = useRef<HTMLDivElement>(null)

  // Load documents and chat history on mount
  useEffect(() => {
    loadDocuments()
    loadChatHistory()
  }, [])

  // Auto-scroll to bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const loadDocuments = async () => {
    try {
      const docs = await apiClient.listDocuments()
      setDocuments(docs)
    } catch (error) {
      console.error('Failed to load documents:', error)
    }
  }

  const loadChatHistory = async () => {
    try {
      const history = await apiClient.getChatHistory()
      setMessages(history)
    } catch (error) {
      console.error('Failed to load chat history:', error)
    }
  }

  const handleSend = async () => {
    if (!input.trim()) return

    const userMessage: ChatMessage = {
      id: Date.now().toString(),
      role: 'user',
      content: input,
      timestamp: new Date().toISOString(),
    }

    setMessages((prev) => [...prev, userMessage])
    setInput('')
    setLoading(true)

    try {
      const response = await apiClient.chat({
        query: input,
        document_ids: selectedDocIds.length > 0 ? selectedDocIds : undefined,
        include_sources: true,
      })

      const assistantMessage: ChatMessage = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: response.answer,
        timestamp: new Date().toISOString(),
        sources: response.sources,
      }

      setMessages((prev) => [...prev, assistantMessage])
    } catch (error) {
      const errorMessage: ChatMessage = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: `Error: ${error instanceof Error ? error.message : 'Failed to get response'}`,
        timestamp: new Date().toISOString(),
      }
      setMessages((prev) => [...prev, errorMessage])
    } finally {
      setLoading(false)
    }
  }

  const handleClear = async () => {
    if (confirm('Clear all chat history?')) {
      try {
        await apiClient.clearChatHistory()
        setMessages([])
      } catch (error) {
        console.error('Failed to clear history:', error)
      }
    }
  }

  const toggleDocumentSelection = (docId: string) => {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    )
  }

  const toggleSourcesExpanded = (messageId: string) => {
    setExpandedSources((prev) => {
      const newSet = new Set(prev)
      if (newSet.has(messageId)) {
        newSet.delete(messageId)
      } else {
        newSet.add(messageId)
      }
      return newSet
    })
  }

  const handleCopyMessage = (content: string) => {
    navigator.clipboard.writeText(content)
    // Could add a toast notification here
  }

  const handleLikeMessage = (messageId: string) => {
    // Could add feedback logging here
    console.log('Liked message:', messageId)
  }

  const handleDislikeMessage = (messageId: string) => {
    // Could add feedback logging here
    console.log('Disliked message:', messageId)
  }

  const handleMoreOptions = (messageId: string) => {
    // Could open a menu with more options
    console.log('More options for message:', messageId)
  }

  const getInitials = (name: string) => {
    return name
      .split(' ')
      .map((word) => word[0])
      .join('')
      .toUpperCase()
      .slice(0, 2)
  }

  const formatTime = (timestamp: string) => {
    const date = new Date(timestamp)
    const now = new Date()
    const isToday = date.toDateString() === now.toDateString()

    if (isToday) {
      return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    } else {
      return date.toLocaleDateString([], { month: 'short', day: 'numeric' })
    }
  }

  const cleanResponseText = (text: string) => {
    // Remove table separators and pipe symbols
    // Convert markdown-like tables to readable format
    
    // Remove lines that are just pipes and dashes (table borders)
    let cleaned = text
      .split('\n')
      .filter(line => {
        const trimmed = line.trim()
        // Skip lines that are just pipes, dashes, and colons (table formatting)
        return !/^[\|\s\-:]+$/.test(trimmed)
      })
      .join('\n')

    // Replace pipe-separated content with newlines for better readability
    // But preserve actual table data by converting to list format
    cleaned = cleaned.replace(/\|\s*([^|]+?)\s*\|/g, (_match, content) => {
      const text = content.trim()
      // Skip empty content
      if (!text || text === '---' || text === '-') return ''
      // Convert to bullet point
      return `• ${text}\n`
    })

    // Clean up multiple consecutive newlines
    cleaned = cleaned.replace(/\n{3,}/g, '\n\n')

    // Remove leading/trailing pipes from lines
    cleaned = cleaned
      .split('\n')
      .map(line => line.replace(/^\|\s*|\s*\|$/g, '').trim())
      .filter(line => line.length > 0)
      .join('\n')

    return cleaned.trim()
  }

  return (
    <div className="chat-page">
      <div className="chat-container">
        {/* Messages */}
        <div className="messages-area">
          {messages.length === 0 ? (
            <div className="empty-state">
              <div className="empty-icon">💬</div>
              <h2>Start a conversation</h2>
              <p>Upload documents and ask questions about their content.</p>
            </div>
          ) : (
            <>
              {messages.map((msg) => (
                <div key={msg.id} className={`message-wrapper message-${msg.role}`}>
                  {/* Avatar and Message */}
                  <div className="message-row">
                    {/* Avatar */}
                    <div className="message-avatar">
                      {msg.role === 'user' ? (
                        <div className="avatar-user">
                          {getInitials('User')}
                        </div>
                      ) : (
                        <div className="avatar-assistant">
                          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
                            {/* Stacked layers icon */}
                            <path d="M12 2L2 7l10 5 10-5-10-5z" />
                            <path d="M2 12l10 5 10-5" />
                            <path d="M2 17l10 5 10-5" />
                          </svg>
                        </div>
                      )}
                    </div>

                    {/* Message Content */}
                    <div className="message-content-wrapper">
                      <div className="message-bubble">
                        <div className="message-text">{msg.role === 'assistant' ? cleanResponseText(msg.content) : msg.content}</div>

                        {/* Action Buttons */}
                        {msg.role === 'assistant' && (
                          <div className="message-actions">
                            <button
                              className="action-btn"
                              title="Copy"
                              onClick={() => handleCopyMessage(msg.content)}
                            >
                              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
                                <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
                              </svg>
                            </button>
                            <button
                              className="action-btn"
                              title="Like"
                              onClick={() => handleLikeMessage(msg.id)}
                            >
                              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3" />
                              </svg>
                            </button>
                            <button
                              className="action-btn"
                              title="Dislike"
                              onClick={() => handleDislikeMessage(msg.id)}
                            >
                              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h2.67A2.31 2.31 0 0 1 22 4v7a2.31 2.31 0 0 1-2.33 2h-2.67" />
                              </svg>
                            </button>
                            <button
                              className="action-btn"
                              title="More"
                              onClick={() => handleMoreOptions(msg.id)}
                            >
                              <svg viewBox="0 0 24 24" fill="currentColor">
                                <circle cx="12" cy="12" r="2" />
                                <circle cx="19" cy="12" r="2" />
                                <circle cx="5" cy="12" r="2" />
                              </svg>
                            </button>
                          </div>
                        )}
                      </div>

                      {/* Sources Footer */}
                      {msg.sources && msg.sources.length > 0 && (
                        <div className="sources-footer">
                          <div
                            className={`sources-indicator ${expandedSources.has(msg.id) ? 'expanded' : ''}`}
                            onClick={() => toggleSourcesExpanded(msg.id)}
                          >
                            <svg className="check-icon" viewBox="0 0 24 24" fill="currentColor">
                              <path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41L9 16.17z" />
                            </svg>
                            <span className="sources-text">
                              Answer grounded in {msg.sources.length} source{msg.sources.length !== 1 ? 's' : ''}
                            </span>
                            <svg className="chevron-icon" viewBox="0 0 24 24" fill="currentColor">
                              <path d="M7 10l5 5 5-5z" />
                            </svg>
                          </div>

                          {/* Expandable Sources List */}
                          <div className={`sources-list ${expandedSources.has(msg.id) ? 'expanded' : ''}`}>
                            {msg.sources.map((source, idx) => (
                              <div key={idx} className="source-item">
                                <div className="source-header">
                                  <span className="source-filename">{source.filename}</span>
                                  <span className="source-page">Page {source.page_number}</span>
                                </div>
                                <div className="source-preview">{source.text_preview}</div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Timestamp */}
                      <div className="message-timestamp">{formatTime(msg.timestamp)}</div>
                    </div>
                  </div>
                </div>
              ))}
              <div ref={messagesEndRef} />
            </>
          )}
        </div>

        {/* Input Area */}
        <div className="input-area">
          {/* Document Filter */}
          {documents.length > 0 && (
            <div className="document-filter">
              <label>Filter by documents (optional):</label>
              <div className="document-checkboxes">
                {documents.map((doc) => (
                  <label key={doc.id} className="checkbox-label">
                    <input
                      type="checkbox"
                      checked={selectedDocIds.includes(doc.id)}
                      onChange={() => toggleDocumentSelection(doc.id)}
                    />
                    <span>{doc.name}</span>
                  </label>
                ))}
              </div>
            </div>
          )}

          {/* Message Input */}
          <div className="input-group">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  handleSend()
                }
              }}
              placeholder={documents.length === 0 ? "Upload documents first to start chatting..." : "Ask a question about your documents... (Shift+Enter for new line)"}
              className="message-input"
              disabled={loading}
            />
            <div className="input-actions">
              <button
                onClick={handleSend}
                disabled={loading || !input.trim() || documents.length === 0}
                className="btn btn-primary"
              >
                {loading ? 'Sending...' : 'Send'}
              </button>
              {messages.length > 0 && (
                <button onClick={handleClear} className="btn btn-secondary">
                  Clear
                </button>
              )}
            </div>
          </div>

          {documents.length === 0 && (
            <p className="help-text">No documents uploaded. Go to the Upload tab to add documents.</p>
          )}
        </div>
      </div>
    </div>
  )
}
