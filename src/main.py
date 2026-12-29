from services.authentication import Authentication
from services.spreadsheet import Spreadsheet
from services.email import send_emails
from services.drive import Drive
from dotenv import load_dotenv
from datetime import datetime
import schedule
import time
import traceback
import os

load_dotenv()
# If modifying these scopes, delete the file token.json.
SCOPES = ['https://www.googleapis.com/auth/drive', 'https://www.googleapis.com/auth/spreadsheets']
CREDENTIALS_PATH =  './src/credentials/credentials.json'
TOKEN_PATH = './src/credentials/token.json' 

# ===============================================
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID")
RANGE = "A1:H20"

# ===============================================
ATA_MAIN_FOLDER_ID = os.getenv("ATA_MAIN_FOLDER_ID")
SENDER_MAIL = os.getenv("SENDER_MAIL")

# ===============================================
drive = None
spreadsheet = None
release_time = None

def main():
    print("Release time:", release_time)
    print("Current time:", datetime.now().strftime("%H:%M:%S"))

    print("Running script!")
    # Uma excecao aqui derrubava o processo inteiro: o container reiniciava
    # alguns segundos depois do horario e o job so voltava na semana seguinte.
    try:
        run_job()
    except Exception:
        traceback.print_exc()
        print("Job failed; waiting for the next scheduled run.")

def run_job():
    spreadsheet.refresh()
    pause_until = spreadsheet.get_pause_until()
    if pause_until is not None and datetime.now().date() <= pause_until:
        print(f"Execucao pausada ate {pause_until.strftime('%d/%m/%Y')}; nenhuma ata criada nem e-mail enviado.")
        return
    if not spreadsheet.has_enough_present():
        print("Sao necessarios pelo menos dois membros presentes para selecionar writer e condutor; nenhuma ata criada nem e-mail enviado.")
        return
    ata_link = drive.copy_weekly_ata(ATA_MAIN_FOLDER_ID)
    students = spreadsheet.get_students()
    # ===============================================
    writer_name, conductor_name = spreadsheet.get_todays_responsibles()
    send_emails(students, writer_name, conductor_name, ata_link, SENDER_MAIL)
    print('-> All done!')

if __name__ == '__main__':
    drive_service, spread_service = Authentication(TOKEN_PATH, CREDENTIALS_PATH, SCOPES).get_services()
    drive = Drive(drive_service)
    spreadsheet = Spreadsheet(spread_service, SPREADSHEET_ID, RANGE)

    # ===============================================
    release_time = spreadsheet.get_time()
    print("Release time:", release_time)

    # ===============================================
    now = datetime.now()
    current_time = now.strftime("%H:%M:%S")
    print("Current time:", current_time)
    
    # ===============================================
    spreadsheet.schedule_job(main)    
    while True:
        schedule.run_pending()
        time.sleep(5)
