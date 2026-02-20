import requests
import os

url = 'https://github.com/tesseract-ocr/tessdata/raw/main/por.traineddata'
out = os.path.join(os.getcwd(), 'outputs', 'por.traineddata')
print('Downloading to', out)
resp = requests.get(url, allow_redirects=True, timeout=120)
resp.raise_for_status()
with open(out, 'wb') as f:
    f.write(resp.content)
print('Downloaded', os.path.exists(out), os.path.getsize(out))
