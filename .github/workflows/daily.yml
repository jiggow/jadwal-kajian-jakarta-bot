name: Daily Kajian Poster

on:
  workflow_dispatch:   # dipicu cron-job.org tiap 04.30 WIB

concurrency:
  group: daily-kajian-poster
  cancel-in-progress: false   # jangan jalan dobel kalau run sebelumnya belum selesai

jobs:
  daily-post:
    runs-on: ubuntu-latest
    timeout-minutes: 20       # otomatis dibatalkan kalau macet
    steps:
      - name: Checkout Repository
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Jalankan Poster Kajian Harian
        env:
          PYTHONUNBUFFERED: "1"
          TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
          TELEGRAM_CHANNEL_ID: ${{ secrets.TELEGRAM_CHANNEL_ID }}
          BUFFER_ACCESS_TOKEN: ${{ secrets.BUFFER_ACCESS_TOKEN }}
        run: |
          pip install requests Pillow
          python -u poster.py
