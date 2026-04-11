import os
import requests
from better_profanity import profanity
from flask import Flask, request, jsonify
from prometheus_flask_exporter import PrometheusMetrics

app = Flask(__name__)
metrics = PrometheusMetrics(app)

profanity.load_censor_words()

AUTH_SERVICE_URL = os.environ.get('AUTH_SERVICE_URL', 'http://auth-service:5000')
IO_SERVICE_URL = os.environ.get('IO_SERVICE_URL', 'http://io-service:5001')


def validate_token(token):
    try:
        resp = requests.post(
            f'{AUTH_SERVICE_URL}/auth/validate',
            json={'token': token},
            timeout=5
        )
        if resp.status_code == 200:
            return resp.json()
        return None
    except requests.RequestException:
        return None


# ── Books (proxy to IO service) ────────────────────────────────────────────

@app.route('/api/books', methods=['GET'])
def get_books():
    q = request.args.get('q', '')
    try:
        resp = requests.get(f'{IO_SERVICE_URL}/books', params={'q': q}, timeout=5)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException:
        return jsonify({'error': 'IO service unavailable'}), 503


@app.route('/api/books/<int:book_id>', methods=['GET'])
def get_book(book_id):
    try:
        resp = requests.get(f'{IO_SERVICE_URL}/books/{book_id}', timeout=5)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException:
        return jsonify({'error': 'IO service unavailable'}), 503


@app.route('/api/books/<int:book_id>/reviews', methods=['GET'])
def get_reviews(book_id):
    try:
        resp = requests.get(f'{IO_SERVICE_URL}/books/{book_id}/reviews', timeout=5)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException:
        return jsonify({'error': 'IO service unavailable'}), 503


# ── Submit review (business logic) ─────────────────────────────────────────

@app.route('/api/reviews', methods=['POST'])
def submit_review():
    data = request.get_json()
    token = data.get('token')
    book_id = data.get('book_id')
    rating = data.get('rating')
    comment = data.get('comment', '')

    if not token or book_id is None or rating is None:
        return jsonify({'error': 'Missing fields: token, book_id, rating required'}), 400

    if not (0 <= int(rating) <= 5):
        return jsonify({'error': 'Rating must be between 0 and 5'}), 400

    # 1. Validate JWT via auth-service
    user_info = validate_token(token)
    if not user_info:
        return jsonify({'error': 'Unauthorized or invalid token'}), 401

    # 2. Filter profanity from comment
    clean_comment = profanity.censor(comment)

    # 3. Persist via io-service
    try:
        resp = requests.post(
            f'{IO_SERVICE_URL}/reviews',
            json={
                'book_id': book_id,
                'user_id': user_info['user_id'],
                'username': user_info['username'],
                'rating': rating,
                'comment': clean_comment
            },
            timeout=5
        )
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException:
        return jsonify({'error': 'IO service unavailable'}), 503


@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok'}), 200


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5002)
