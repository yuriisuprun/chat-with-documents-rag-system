"""
RAG (Retrieval-Augmented Generation) service.

Orchestrates retrieval, context assembly, and LLM generation.
"""

from typing import Optional

from app.core.config import settings
from app.core.exceptions import LLMUnavailableException, RAGException
from app.core.logging import get_logger
from app.infrastructure.llm.base import LLMProvider
from app.infrastructure.llm.groq_provider import GroqProvider
from app.infrastructure.llm.ollama_provider import OllamaProvider
from app.infrastructure.vectorstore.base import RetrievedChunk
from app.prompts.rag_prompt import build_rag_prompt, build_sufficiency_check_prompt
from app.services.retrieval_service import RetrievalService

logger = get_logger(__name__)


def get_llm_provider() -> LLMProvider:
    """
    Get LLM provider based on configuration.

    Returns:
        Configured LLM provider instance

    Raises:
        RAGException: If provider configuration is invalid
    """
    if settings.llm_provider == "groq":
        return GroqProvider()
    elif settings.llm_provider == "ollama":
        return OllamaProvider()
    else:
        raise RAGException(f"Unknown LLM provider: {settings.llm_provider}")


class RAGService:
    """Service for retrieval-augmented generation."""

    def __init__(
        self,
        retrieval_service: Optional[RetrievalService] = None,
        llm_provider: Optional[LLMProvider] = None,
    ):
        """
        Initialize RAG service.

        Args:
            retrieval_service: Retrieval service (creates new if not provided)
            llm_provider: LLM provider (creates provider based on settings if not provided)
        """
        self.retrieval_service = retrieval_service or RetrievalService()
        self.llm_provider = llm_provider or get_llm_provider()

        logger.debug(
            f"RAGService initialized: llm_provider={settings.llm_provider}, "
            f"llm_model={self.llm_provider.get_model_name()}"
        )

    def answer_question(
        self,
        question: str,
        document_ids: Optional[list[str]] = None,
        top_k: int = 4,
    ) -> dict:
        """
        Answer a question by finding relevant documents and generating a response.

        Process:
        1. Find relevant document chunks using semantic search
        2. Combine chunks into context
        3. Optionally verify context is sufficient
        4. Use LLM to generate answer based on context
        5. Return answer with source references

        Args:
            question: The question to answer
            document_ids: If provided, only search these documents
            top_k: Number of document chunks to retrieve

        Returns:
            Dictionary containing:
            - query: Original question
            - answer: Generated answer text
            - sources: List of source documents with page numbers
            - context_sufficient: Whether context was adequate
            - retrieval_count: Number of chunks used

        Raises:
            RAGException: If any step in the pipeline fails
        """
        try:
            logger.info(f"Processing question: '{question[:60]}...'")

            # Step 1: Find relevant document chunks
            context_chunks = self._retrieve_context(question, document_ids, top_k)

            # Step 2: Combine chunks into readable context
            combined_context = self._prepare_context(context_chunks)

            # Step 3: Check if we have enough relevant information
            context_quality = self._assess_context_quality(question, combined_context)

            # Step 4: Generate answer using LLM
            generated_answer = self._generate_answer(question, combined_context)

            # Step 5: Extract source references from retrieved chunks
            source_list = self._extract_source_references(context_chunks)

            # Build and return result
            result = {
                "query": question,
                "answer": generated_answer,
                "sources": source_list,
                "context_sufficient": context_quality,
                "retrieval_count": len(context_chunks),
            }

            logger.info(
                f"Answer generated successfully. "
                f"Used {len(context_chunks)} chunks from {len(source_list)} sources."
            )
            return result

        except RAGException:
            raise
        except Exception as e:
            logger.error(f"Answer generation failed: {e}")
            raise RAGException(f"Could not answer question: {str(e)}")

    def _retrieve_context(
        self,
        question: str,
        document_ids: Optional[list[str]],
        top_k: int,
    ) -> list[RetrievedChunk]:
        """
        Find document chunks most relevant to the question.

        Args:
            question: The question to answer
            document_ids: Optional list of documents to search
            top_k: Number of chunks to retrieve

        Returns:
            List of relevant document chunks

        Raises:
            RAGException: If retrieval fails
        """
        try:
            logger.debug("Step 1: Searching for relevant document chunks")
            chunks = self.retrieval_service.retrieve(
                query=question,
                top_k=top_k,
                document_ids=document_ids,
            )
            logger.debug(f"Retrieved {len(chunks)} relevant chunks")
            return chunks
        except Exception as e:
            logger.error(f"Could not retrieve relevant documents: {e}")
            raise RAGException(f"Document search failed: {str(e)}")

    def _prepare_context(self, chunks: list[RetrievedChunk]) -> str:
        """
        Combine document chunks into a readable context for the LLM.

        Chunks are sorted by page number for logical flow.
        Each chunk is labeled with its source (page number, etc).

        Args:
            chunks: Retrieved document chunks

        Returns:
            Formatted context string ready for LLM

        Raises:
            RAGException: If context assembly fails
        """
        try:
            logger.debug("Step 2: Combining document chunks into context")

            if not chunks:
                logger.debug("No chunks to combine")
                return ""

            # Sort chunks by page number for readability
            sorted_chunks = sorted(
                chunks,
                key=lambda x: (
                    x.metadata.get("page_number", 0),
                    x.metadata.get("chunk_index", 0),
                )
            )

            # Format each chunk with source information
            formatted_parts = []
            for chunk in sorted_chunks:
                page_num = chunk.metadata.get("page_number", "?")
                formatted_part = f"[Page {page_num}]\n{chunk.text}"
                formatted_parts.append(formatted_part)

            # Join all parts with clear separation
            full_context = "\n\n---\n\n".join(formatted_parts)

            # Warn if context is very large
            context_size_mb = len(full_context) / (1024 * 1024)
            if context_size_mb > 1:
                logger.warning(f"Large context assembled ({context_size_mb:.1f}MB)")

            # Truncate if too large for LLM
            if len(full_context) > settings.rag_max_context_tokens * 4:
                logger.warning(
                    f"Context too large ({len(full_context)} chars), "
                    f"truncating to {settings.rag_max_context_tokens * 4}"
                )
                full_context = full_context[: settings.rag_max_context_tokens * 4]

            logger.debug(f"Context prepared: {len(full_context)} characters")
            return full_context

        except Exception as e:
            logger.error(f"Could not prepare context: {e}")
            raise RAGException(f"Context preparation failed: {str(e)}")

    def _assess_context_quality(self, question: str, context: str) -> bool:
        """
        Assess whether the retrieved context is sufficient to answer the question.

        Optionally uses LLM to validate relevance. Can be disabled in config.

        Args:
            question: The question being answered
            context: The retrieved context

        Returns:
            True if context appears sufficient, False otherwise
        """
        try:
            logger.debug("Step 3: Assessing context quality")

            if not settings.rag_check_sufficiency or not context:
                logger.debug("Context quality check disabled or no context")
                return bool(context)

            # Use LLM to assess sufficiency
            assessment = self._llm_assess_sufficiency(question, context)
            logger.debug(f"Context quality assessment: {assessment}")
            return assessment

        except Exception as e:
            logger.warning(f"Context assessment failed: {e}, assuming sufficient")
            return False

    def _llm_assess_sufficiency(self, question: str, context: str) -> bool:
        """
        Use LLM to determine if context is sufficient for answering question.

        Args:
            question: The question
            context: Retrieved document context

        Returns:
            True if LLM thinks context is sufficient
        """
        try:
            prompt = build_sufficiency_check_prompt(question, context)
            response = self.llm_provider.generate(prompt, temperature=0.0)

            # Extract first word (should be SUFFICIENT or INSUFFICIENT)
            import re
            response_clean = response.upper().strip()
            words = re.findall(r'\b[A-Z]+\b', response_clean)

            if words and words[0] == "SUFFICIENT":
                logger.debug(f"LLM assessment: SUFFICIENT")
                return True
            else:
                logger.debug(f"LLM assessment: INSUFFICIENT (response: {response_clean})")
                return False

        except Exception as e:
            logger.warning(f"LLM sufficiency check failed: {e}")
            return False

    def _generate_answer(self, question: str, context: str) -> str:
        """
        Use LLM to generate answer based on question and context.

        Args:
            question: The question to answer
            context: Retrieved document context

        Returns:
            Generated answer text

        Raises:
            LLMUnavailableException: If LLM is not accessible
        """
        try:
            logger.debug("Step 4: Generating answer using LLM")
            prompt = build_rag_prompt(question, context)
            answer = self.llm_provider.generate(prompt)
            logger.debug(f"Answer generated: {len(answer)} characters")
            return answer
        except LLMUnavailableException as e:
            logger.error(f"LLM service unavailable: {e}")
            raise
        except Exception as e:
            logger.error(f"Answer generation failed: {e}")
            raise LLMUnavailableException(f"Could not generate answer: {str(e)}")

    def _extract_source_references(
        self,
        chunks: list[RetrievedChunk],
    ) -> list[dict]:
        """
        Extract unique source references from retrieved chunks.

        Each unique document/page combination is included once,
        with the highest relevance score from that source.

        Args:
            chunks: Retrieved document chunks

        Returns:
            List of source references, each with:
            - filename: Document file name
            - page_number: Page in document
            - similarity_score: Relevance score (0.0 to 1.0)
            - text_preview: First 200 characters of content
        """
        try:
            logger.debug("Step 5: Extracting source references")

            # Deduplicate sources, keeping highest similarity score
            sources_dict = {}

            for chunk in chunks:
                # Create unique key for this source location
                source_key = (
                    chunk.metadata.get("document_id"),
                    chunk.metadata.get("page_number"),
                    chunk.metadata.get("filename"),
                )

                similarity_score = chunk.similarity_score
                logger.debug(
                    f"Source: {source_key[2]} page {source_key[1]}, "
                    f"similarity: {similarity_score:.3f}"
                )

                # Keep the highest similarity score for this source
                if source_key not in sources_dict:
                    text_preview = chunk.text[:200] if chunk.text else ""

                    sources_dict[source_key] = {
                        "filename": chunk.metadata.get("filename", "Unknown"),
                        "page_number": chunk.metadata.get("page_number", 0),
                        "document_id": chunk.metadata.get("document_id", "Unknown"),
                        "chunk_index": chunk.metadata.get("chunk_index", 0),
                        "similarity_score": similarity_score,
                        "text_preview": text_preview,
                    }
                elif similarity_score > sources_dict[source_key]["similarity_score"]:
                    # Update if we found a higher similarity score
                    sources_dict[source_key]["similarity_score"] = similarity_score

            # Convert to sorted list
            sources_list = list(sources_dict.values())
            sources_list.sort(key=lambda x: x.get("page_number", 0))

            logger.debug(f"Extracted {len(sources_list)} unique source(s)")
            return sources_list

        except Exception as e:
            logger.error(f"Could not extract sources: {e}")
            return []
