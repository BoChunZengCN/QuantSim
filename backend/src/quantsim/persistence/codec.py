from pydantic import BaseModel


def dump_model(model: BaseModel) -> str:
    return model.model_dump_json()


def load_model(model_type: type[BaseModel], payload: str) -> BaseModel:
    return model_type.model_validate_json(payload)
