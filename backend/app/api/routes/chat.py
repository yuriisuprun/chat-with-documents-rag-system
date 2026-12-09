"""
Chat endpoint for RAG question answering.

Handles question answering using the RAG pipeline with source references.
Includes input validation and prompt injection defense (Phase 8).
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, status, Depends

from app.api.dependencies import get_rag_service
from app.core.config import settings
from app.core.exceptions import RAGException, ValidationException, LLMUnavailableException
from app.core.logging import get_logger
from app.core.prompt_defense import get_prompt_defense
from app.core.validators import (
    detect_prompt_injection,
    sanitize_text,
    validate_query_length,
)
from app.schemas.chat import ChatRequest, ChatResponse, SourceReference
from app.services.rag_service import RAGService

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1", tags=["chat"])


@router.options("/chat", include_in_schema=False)
async def options_chat():
    """Handle CORS preflight for chat endpoint."""
    return None


@router.options("/chat/history", include_in_schema=False)
async def options_chat_history():
    """Handle CORS preflight for chat history endpoint."""
    return None


@router.get(
    "/chat/history",
    response_model=list,
    summary="Get Chat History",
    status_code=status.HTTP_200_OK,
)
async def get_chat_history() -> list:
    """
    Get chat history for the current session.

    Returns:
        List of chat messages (empty for now - Phase 7 will add persistence)
    """
    try:
        logger.debug("Getting chat history")
        # Phase 7 will add database integration to persist chat history
        return []
    except Exception as e:
        logger.error(f"Error getting chat history: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to get chat history",
        )


@router.delete(
    "/chat/history",
    summary="Clear Chat History",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def clear_chat_history():
    """
    Clear chat history for the current session.

    Returns:
        204 No Content
    """
    try:
        logger.debug("Clearing chat history")
        # Phase 7 will add database integration
        return None
    except Exception as e:
        logger.error(f"Error clearing chat history: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to clear chat history",
        )


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="Ask Question About Documents",
    status_code=status.HTTP_200_OK,
)
async def chat(
    request: ChatRequest,
    rag_service: RAGService = Depends(get_rag_service),
) -> ChatResponse:
    """
    Ask a question about indexed documents.

    This endpoint uses RAG (Retrieval-Augmented Generation) to:
    1. Find relevant document sections
    2. Generate an answer based on those sections
    3. Return the answer with source references

    Args:
        request: ChatRequest containing:
            - query: The question to ask
            - document_ids: Optional list of documents to search
            - include_sources: Whether to return source citations

        rag_service: RAG service for question answering (auto-injected)

    Returns:
        ChatResponse with:
        - answer: The generated answer
        - sources: List of source documents with page numbers
        - context_sufficient: Whether enough context was available

    Raises:
        400: Query is invalid (too long, malicious, etc.)
        503: LLM service is unavailable
        500: Unexpected error in processing
    """
    try:
        # Step 1: Validate and clean user input
        validated_query = _validate_and_sanitize_query(request.query)

        # Step 2: Check for security threats
        _check_for_prompt_injection(validated_query)

        # Step 3: Generate answer using RAG pipeline
        rag_result = _generate_answer_using_rag(
            rag_service=rag_service,
            query=validated_query,
            document_ids=request.document_ids,
        )

        # Step 4: Extract and format source references
        formatted_sources = _format_source_references(
            sources=rag_result.get("sources", []),
            include_sources=request.include_sources,
        )

        # Step 5: Build and return response
        return ChatResponse(
            query=request.query,  # Return original query
            answer=rag_result.get("answer", ""),
            sources=formatted_sources,
            context_sufficient=rag_result.get("context_sufficient", False),
            error=None,
        )

    except HTTPException:
        # Re-raise HTTP errors (they have proper status codes)
        raise
    except Exception as e:
        logger.error(f"Unexpected error in chat: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process your question",
        )


def _validate_and_sanitize_query(query: str) -> str:
    """
    Validate and clean user input.

    Args:
        query: User's question

    Returns:
        Cleaned query ready for processing

    Raises:
        HTTPException: If query is invalid
    """
    # Remove whitespace and harmful characters
    cleaned_query = sanitize_text(query)
    logger.info(f"Chat request: '{cleaned_query[:60]}...'")

    # Check query length
    try:
        validate_query_length(cleaned_query, max_length=settings.max_query_length)
    except ValidationException as e:
        logger.warning(f"Invalid query: {e.message}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e.message),
        )

    return cleaned_query


def _check_for_prompt_injection(query: str) -> None:
    """
    Check if query looks like a prompt injection attack.

    Args:
        query: User's question

    Raises:
        HTTPException: If suspicious activity detected (optional)
    """
    prompt_defense = get_prompt_defense()
    detection = prompt_defense.detect(query)

    if detection.is_suspicious:
        logger.warning(f"Possible injection attempt: {detection.severity}")
        # Currently logs only - doesn't block
        # In production, can enable: raise HTTPException(status_code=400)


def _generate_answer_using_rag(
    rag_service: RAGService,
    query: str,
    document_ids: Optional[list[str]],
) -> dict:
    """
    Use RAG service to answer the question.

    Args:
        rag_service: RAG service instance
        query: The question
        document_ids: Optional document filter

    Returns:
        RAG result with answer and sources

    Raises:
        HTTPException: If RAG fails
    """
    try:
        result = rag_service.answer_question(
            question=query,
            document_ids=document_ids,
            top_k=8,  # Retrieve more chunks for better context
        )
        return result
    except LLMUnavailableException as e:
        logger.error(f"LLM unavailable: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"The AI service is currently unavailable. "
                f"Please ensure {settings.llm_provider} is running and accessible."
            ),
        )
    except RAGException as e:
        logger.error(f"RAG pipeline error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not generate an answer. Please try rephrasing your question.",
        )


def _format_source_references(
    sources: list[dict],
    include_sources: bool,
) -> list[SourceReference]:
    """
    Convert raw sources from RAG into formatted response objects.

    Args:
        sources: Raw source data from RAG
        include_sources: Whether user wants sources included

    Returns:
        List of SourceReference objects
    """
    if not include_sources:
        return []

    formatted_sources = []
    for source in sources:
        source_ref = SourceReference(
            document_id=source.get("document_id", "unknown"),
            filename=source.get("filename", "Unknown"),
            page_number=source.get("page_number", 0),
            chunk_index=source.get("chunk_index", 0),
            similarity_score=source.get("similarity_score", 0.0),
            text_preview=source.get("text_preview", ""),
        )
        formatted_sources.append(source_ref)

    logger.debug(f"Formatted {len(formatted_sources)} source(s)")
    return formatted_sources
