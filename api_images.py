"""POST /api/stories/<story_id>/illustration — картинка к сцене."""

from flask import Blueprint

import images

from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    read_json_body,
    require_uuid,
    validate_query_fields,
)

images_api = Blueprint("images_api", __name__, url_prefix="/api/stories")


@images_api.post("/<story_id>/illustration")
@protected()
def story_illustration(story_id):
    validate_query_fields()

    body = read_json_body(
        allowed_fields={"message_id"},
        required_fields={"message_id"},
        maximum_bytes=1024,
    )

    message_id = str(body["message_id"])

    if not message_id.isdigit() or len(message_id) > 18:
        raise APIError("INVALID_MESSAGE", "Некорректная сцена.", 400)

    try:
        image = images.illustrate(
            current_user_id(),
            require_uuid(story_id),
            int(message_id),
        )
    except images.ImageError as error:
        raise APIError(error.code, error.message, error.status) from None

    return api_response({"image": image})


def register_image_routes(app):
    app.register_blueprint(images_api)
