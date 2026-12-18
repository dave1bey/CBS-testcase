#!/usr/bin/env bash
set -o errexit

pip install --upgrade pip
pip install -r requirements/render.txt

pushd tcms
npm install --include=dev
./node_modules/.bin/webpack
popd

python manage.py migrate --noinput --settings=tcms.settings.render
python manage.py render_bootstrap --settings=tcms.settings.render
python manage.py collectstatic --noinput --settings=tcms.settings.render
