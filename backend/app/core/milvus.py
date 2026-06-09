from pymilvus import Collection, CollectionSchema, DataType, FieldSchema, connections, utility

from backend.app.core.config import get_settings


COLLECTION_NAME = "superbiz_knowledge_chunks"
ID_MAX_LENGTH = 128
CONTENT_MAX_LENGTH = 8192


class MilvusManager:
    def __init__(self) -> None:
        self._collection: Collection | None = None

    def get_collection(self) -> Collection:
        if self._collection is None:
            self._collection = self._connect_and_prepare_collection()
        return self._collection

    def _connect_and_prepare_collection(self) -> Collection:
        settings = get_settings()
        if not connections.has_connection("default"):
            connections.connect(
                alias="default",
                host=settings.milvus_host,
                port=str(settings.milvus_port),
            )

        if not utility.has_collection(COLLECTION_NAME):
            collection = self._create_collection(settings.embedding_dimension)
        else:
            collection = Collection(COLLECTION_NAME)

        collection.load()
        return collection

    def _create_collection(self, dimension: int) -> Collection:
        fields = [
            FieldSchema(
                name="id",
                dtype=DataType.VARCHAR,
                max_length=ID_MAX_LENGTH,
                is_primary=True,
            ),
            FieldSchema(
                name="vector",
                dtype=DataType.FLOAT_VECTOR,
                dim=dimension,
            ),
            FieldSchema(
                name="content",
                dtype=DataType.VARCHAR,
                max_length=CONTENT_MAX_LENGTH,
            ),
            FieldSchema(
                name="metadata",
                dtype=DataType.JSON,
            ),
        ]
        schema = CollectionSchema(
            fields=fields,
            description="SuperBiz knowledge document chunks",
            enable_dynamic_field=False,
        )
        collection = Collection(COLLECTION_NAME, schema=schema, num_shards=2)
        collection.create_index(
            field_name="vector",
            index_params={
                "metric_type": "COSINE",
                "index_type": "IVF_FLAT",
                "params": {"nlist": 128},
            },
        )
        return collection

    def close(self) -> None:
        if self._collection is not None:
            self._collection.release()
            self._collection = None
        if connections.has_connection("default"):
            connections.disconnect("default")


milvus_manager = MilvusManager()
