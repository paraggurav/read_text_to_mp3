from flask import Flask, render_template, request, send_file, jsonify
from gtts import gTTS
from gtts.tts import gTTSError
from werkzeug.utils import secure_filename
import os
import docx
import PyPDF2
import pandas as pd
import logging
import time
import uuid
current_filename = str(uuid.uuid4())


app = Flask(__name__)

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
handler = logging.FileHandler('app.log')
handler.setLevel(logging.INFO)
logger.addHandler(handler)

LANGUAGES = {
    'en-us': 'American Female',
    'en-uk': 'British Female',
    'en-au': 'Australian Female',
    'en-in': 'Indian English Female',
    'hi': 'Hindi Female',
    'fr': 'French Female',
    'es': 'Spanish Female',
    'it': 'Italian Female',
    'ja': 'Japanese Female',
    'ko': 'Korean Female'
}

VOICE_TONES = {
    'sweet': {'slow': False, 'tld': 'com'},
    'gentle': {'slow': True, 'tld': 'co.uk'},
    'energetic': {'slow': False, 'tld': 'com.au'},
    'soft': {'slow': True, 'tld': 'ca'},
    'indian_melodious': {'slow': False, 'tld': 'co.in'},
    'indian_soft': {'slow': True, 'tld': 'co.in'}
}

ALLOWED_EXTENSIONS = {'csv', 'pdf', 'docx', 'txt'}

current_filename = 'speech'


def generate_tts_with_retry(text, lang, slow, tld, retries=3, delay=2):
    """Retry gTTS if rate-limited (429 error)."""
    for attempt in range(retries):
        try:
            tts = gTTS(text=text, lang=lang, slow=slow, tld=tld)
            return tts
        except gTTSError as e:
            if '429' in str(e):
                wait = delay * (2 ** attempt)
                logger.warning(f"Rate limit hit. Retrying in {wait}s (attempt {attempt + 1})...")
                time.sleep(wait)
            else:
                raise
    raise RuntimeError("Failed to generate TTS after retries due to rate-limiting.")


def read_file_content(file):
    try:
        filename = secure_filename(file.filename)
        content = ""

        if filename.endswith('.txt'):
            try:
                content = file.read().decode('utf-8')
            except UnicodeDecodeError:
                logger.error("Error decoding text file")
                raise ValueError("Invalid text file encoding")

        elif filename.endswith('.csv'):
            try:
                df = pd.read_csv(file)
                content = ' '.join(df.to_string().split('\n'))
            except pd.errors.EmptyDataError:
                logger.error("Empty CSV file")
                raise ValueError("The CSV file is empty")
            except Exception as e:
                logger.error(f"CSV reading error: {str(e)}")
                raise ValueError("Error processing CSV file")

        elif filename.endswith('.pdf'):
            try:
                pdf_reader = PyPDF2.PdfReader(file)
                for page in pdf_reader.pages:
                    content += page.extract_text()
                if not content.strip():
                    raise ValueError("No readable text found in PDF")
            except Exception as e:
                logger.error(f"PDF reading error: {str(e)}")
                raise ValueError("Error processing PDF file")

        elif filename.endswith(('.doc', '.docx')):
            try:
                doc = docx.Document(file)
                content = ' '.join([paragraph.text for paragraph in doc.paragraphs])
            except Exception as e:
                logger.error(f"DOCX reading error: {str(e)}")
                raise ValueError("Error processing DOCX file")

        return content

    except Exception as e:
        logger.error(f"File processing error: {str(e)}")
        raise


@app.route('/upload', methods=['POST'])
def upload_file():
    try:
        global current_filename
        if 'file' not in request.files:
            raise ValueError("No file part in the request")

        file = request.files['file']
        if not file.filename:
            raise ValueError("No file selected")

        if not any(file.filename.endswith(ext) for ext in ALLOWED_EXTENSIONS):
            raise ValueError(f"Invalid file type. Allowed types: {', '.join(ALLOWED_EXTENSIONS)}")

        current_filename = os.path.splitext(secure_filename(file.filename))[0]
        content = read_file_content(file)

        return jsonify({'content': content, 'status': 'success'})

    except ValueError as ve:
        logger.warning(f"Validation error: {str(ve)}")
        return jsonify({'error': str(ve), 'status': 'error'}), 400

    except Exception as e:
        logger.error(f"Unexpected error in upload: {str(e)}")
        return jsonify({'error': 'Internal server error', 'status': 'error'}), 500


@app.route('/', methods=['GET', 'POST'])
def home():
    try:
        if request.method == 'POST':
            language = request.form.get('language', 'en-us')
            voice_tone = request.form.get('voice_tone', 'sweet')
            text = request.form.get('text', '').strip()

            if not text:
                raise ValueError("Text content cannot be empty")

            voice_config = VOICE_TONES[voice_tone]
            tld = 'co.in' if language in ['hi', 'en-in'] else voice_config['tld']

            # Use retry function to handle 429 errors
            tts = generate_tts_with_retry(
                text=text,
                lang=language.split('-')[0],
                slow=voice_config['slow'],
                tld=tld
            )

            audio_path = f'static/{current_filename}.mp3'
            tts.save(audio_path)

            return render_template('index.html',
                                   audio_file=f'{current_filename}.mp3',
                                   languages=LANGUAGES,
                                   voice_tones=VOICE_TONES,
                                   selected_lang=language,
                                   selected_tone=voice_tone,
                                   text=text)

        return render_template('index.html',
                               languages=LANGUAGES,
                               voice_tones=VOICE_TONES,
                               selected_lang='en-us',
                               selected_tone='sweet')

    except ValueError as ve:
        logger.warning(f"Validation error: {str(ve)}")
        return render_template('index.html',
                               error=str(ve),
                               languages=LANGUAGES,
                               voice_tones=VOICE_TONES)

    except Exception as e:
        logger.error(f"Unexpected error in home route: {str(e)}")
        return render_template('index.html',
                               error="An unexpected error occurred",
                               languages=LANGUAGES,
                               voice_tones=VOICE_TONES)


@app.route('/download')
def download():
    try:
        audio_path = f'static/{current_filename}.mp3'
        if not os.path.exists(audio_path):
            raise FileNotFoundError("Audio file not found")

        return send_file(audio_path,
                         as_attachment=True,
                         download_name=f'{current_filename}.mp3')

    except FileNotFoundError as fe:
        logger.error(f"File not found: {str(fe)}")
        return jsonify({'error': 'Audio file not found', 'status': 'error'}), 404

    except Exception as e:
        logger.error(f"Download error: {str(e)}")
        return jsonify({'error': 'Error downloading file', 'status': 'error'}), 500


if __name__ == '__main__':
    try:
        os.makedirs('static', exist_ok=True)
        # app.run(debug=True)
        app.run(host='0.0.0.0', port=5000, debug=True)
    except Exception as e:
        logger.critical(f"Application startup error: {str(e)}")
