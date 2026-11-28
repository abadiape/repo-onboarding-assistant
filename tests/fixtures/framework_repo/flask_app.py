from flask import Blueprint as BP
from flask import Flask as Application

app = Application(__name__)
blueprint = BP("items", __name__)


@app.route("/hello", methods=["GET", "POST"])
def hello():
    return "hello"


@blueprint.route("/items")
def items():
    return "items"


app.register_blueprint(blueprint)
app.register_blueprint(missing_blueprint)
