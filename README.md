# Himyagiri Venture

Flask + SQLAlchemy trek booking platform featuring catalog filtering, itinerary detail pages, batch seat counts, /suggest trek matching, /my-bookings lookup and cancellation with seat release, /receipt/<int:booking_id> booking summaries, CSV exports, and Razorpay signature verification.

## Quick Run (Windows PowerShell)

1. Open PowerShell in: D:\Desktop\Himyagiri Venture\himyagiri_venture
2. Run project check:
   & "C:\Users\Sainath\AppData\Local\Python\pythoncore-3.15-64\python.exe" check_project.py
3. Start Flask app:
   & "C:\Users\Sainath\AppData\Local\Python\pythoncore-3.15-64\python.exe" app.py

## Production Start

gunicorn app:app
