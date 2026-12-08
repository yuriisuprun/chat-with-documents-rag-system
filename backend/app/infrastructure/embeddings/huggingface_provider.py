"""
HuggingFace Sentence Transformers embedding provider.

Converts text to semantic embeddings using sentence-transformers library.
Implements singleton pattern to minimize memory usage (one model loaded).
"""

from typing import Optional

from app.core.config import settings
from app.core.exceptions import EmbeddingException
from app.core.logging import get_logger
from app.infrastructure.embeddings.base import EmbeddingProvider

logger = get_logger(__name__)


class HuggingFaceEmbeddingProvider(EmbeddingProvider):
    """
    Converts text to semantic embeddings using HuggingFace sentence-transformers.

    Key Features:
    - Singleton pattern: Only one model instance loaded (memory efficient)
    - Lazy loading: Model loaded only on first use
    - Batch processing: Efficient encoding of multiple texts
    - Configurable: Device (CPU/GPU), normalization, model selection
    """

    _instance: Optional["HuggingFaceEmbeddingProvider"] = None
    _model = None
    _initialized = False

    def __new__(cls):
        """Enforce singleton pattern - only one instance allowed."""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        """
        Initialize the embedding provider.

        Uses lazy loading - model is not downloaded/loaded until first use.
        """
        # Skip if already initialized
        if self._initialized:
            return

        self.model_name = settings.embedding_model
        self.device = settings.embedding_device
        self.normalize = settings.embedding_normalize
        self._model = None
        self._initialized = True

        logger.info(
            f"Embedding provider initialized: "
            f"model={self.model_name}, device={self.device}, normalize={self.normalize}"
        )

    def _load_model(self) -> None:
        """
        Download and load the embedding model on first use.

        This is called lazily (when needed) to avoid delays during app startup.
        The model is cached after first load.

        Raises:
            EmbeddingException: If model download or loading fails
        """
        # Skip if already loaded
        if self._model is not None:
            return

        try:
            logger.info(f"Loading embedding model: {self.model_name}")
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(
                self.model_name,
                device=self.device,
            )
            logger.info(
                f"Model loaded successfully. "
                f"Dimension: {self.get_embedding_dimension()}, "
                f"Device: {self.device}"
            )
        except Exception as e:
            logger.error(f"Model loading failed: {e}")
            raise EmbeddingException(
                f"Could not load embedding model '{self.model_name}': {str(e)}"
            )

    def embed_text(self, text: str) -> list[float]:
        """
        Convert a single text to an embedding vector.

        Args:
            text: Text to convert to embedding

        Returns:
            Embedding vector as list of floats (e.g., 384 dims for all-MiniLM-L6-v2)

        Raises:
            EmbeddingException: If embedding fails
        """
        try:
            self._load_model()

            # Convert text to vector
            embedding = self._model.encode(
                text,
                normalize_embeddings=self.normalize,
                convert_to_numpy=False,  # Keep as torch tensor (more efficient)
            )

            return embedding.tolist()

        except Exception as e:
            logger.error(f"Text embedding failed: {e}")
            raise EmbeddingException(f"Could not embed text: {str(e)}")

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """
        Convert multiple texts to embedding vectors efficiently.

        Uses batch processing for speed and memory efficiency.

        Args:
            texts: List of texts to convert

        Returns:
            List of embedding vectors (each is a list of floats)

        Raises:
            EmbeddingException: If embedding fails
        """
        try:
            self._load_model()

            # Encode all texts in batches
            embeddings = self._model.encode(
                texts,
                normalize_embeddings=self.normalize,
                convert_to_numpy=False,     # More memory efficient
                show_progress_bar=False,    # Don't clutter server logs
                batch_size=32,              # Process 32 at a time
                device=self.device,
            )

            # Convert to list of lists
            return [emb.tolist() for emb in embeddings]

        except Exception as e:
            logger.error(f"Batch embedding failed: {e}")
            raise EmbeddingException(f"Could not embed texts: {str(e)}")

    def get_embedding_dimension(self) -> int:
        """
        Get the dimension of embeddings produced by this model.

        For example:
        - all-MiniLM-L6-v2: 384 dimensions
        - all-mpnet-base-v2: 768 dimensions

        Returns:
            Number of dimensions in embedding vectors

        Raises:
            EmbeddingException: If dimension cannot be determined
        """
        try:
            self._load_model()
            return self._model.get_embedding_dimension()
        except Exception as e:
            logger.error(f"Could not get embedding dimension: {e}")
            raise EmbeddingException(f"Failed to get dimension: {str(e)}")

    def get_model_name(self) -> str:
        """
        Get the name of the embedding model.

        Returns:
            Model name (e.g., "sentence-transformers/all-MiniLM-L6-v2")
        """
        return self.model_name
