set dotenv-load

uv := "uv run"
manage := uv + " manage.py"

default:
    @just --list

sync:
    uv sync

run host="127.0.0.1" port="8000":
    {{ manage }} runserver {{ host }}:{{ port }}

migrate:
    {{ manage }} migrate

makemigrations app="":
    {{ manage }} makemigrations {{ app }}

shell:
    {{ manage }} shell

createsuperuser:
    {{ manage }} createsuperuser

test:
    {{ manage }} test

collectstatic:
    {{ manage }} collectstatic --noinput

check:
    {{ manage }} check

manage *args:
    {{ manage }} {{ args }}
