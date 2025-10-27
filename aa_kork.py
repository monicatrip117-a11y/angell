"""
SINGLE WORKER Electoral Scraper - REQUESTS VERSION
=====================================================================================
Exact replica of Selenium version using requests library
Test this locally first, then scale to 10 workers
"""

import pandas as pd
import time
import json
import os
import base64
import numpy as np
import cv2
import string
import tensorflow as tf
from tensorflow.keras.models import load_model
from PIL import Image
import io
import requests


class CaptchaSolver:
    def __init__(self, model_path):
        print(f"Loading CAPTCHA model...")
        self.IMG_WIDTH = 120
        self.IMG_HEIGHT = 40
        self.CAPTCHA_LENGTH = 6
        self.CHARS = string.ascii_lowercase + string.digits
        self.CHAR_TO_IDX = {char: idx for idx, char in enumerate(self.CHARS)}
        self.IDX_TO_CHAR = {idx: char for char, idx in self.CHAR_TO_IDX.items()}
        self.model = load_model(model_path, compile=False)
        print(f"CAPTCHA model loaded successfully!")

    def preprocess_image(self, image_array):
        try:
            if len(image_array.shape) == 3:
                gray = cv2.cvtColor(image_array, cv2.COLOR_BGR2GRAY)
            else:
                gray = image_array
            gray = cv2.resize(gray, (self.IMG_WIDTH, self.IMG_HEIGHT))
            gray = cv2.GaussianBlur(gray, (3, 3), 0)
            gray = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)
            gray = gray.astype(np.float32) / 255.0
            if gray.mean() > 0.5:
                gray = 1.0 - gray
            gray = np.clip((gray - 0.5) * 1.2 + 0.5, 0, 1)
            gray = np.expand_dims(gray, axis=-1)
            gray = np.expand_dims(gray, axis=0)
            return gray
        except:
            return None

    def solve_captcha(self, image_array):
        try:
            processed_img = self.preprocess_image(image_array)
            if processed_img is None:
                return None, 0
            predictions = self.model.predict(processed_img, verbose=0)
            result_chars = []
            confidences = []
            for pos in range(self.CAPTCHA_LENGTH):
                pos_probs = predictions[pos][0]
                char_idx = np.argmax(pos_probs)
                char = self.IDX_TO_CHAR[char_idx]
                confidence = float(pos_probs[char_idx])
                result_chars.append(char)
                confidences.append(confidence)
            result_text = ''.join(result_chars)
            avg_confidence = np.mean(confidences) * 100
            print(f"Solved: '{result_text}' ({avg_confidence:.1f}%)")
            return result_text, avg_confidence
        except:
            return None, 0


class RequestsElectoralScraper:
    def __init__(self, captcha_model_path):
        print(f"Initializing SINGLE WORKER Electoral Scraper...")
        self.captcha_solver = CaptchaSolver(captcha_model_path)

        # Create session
        self.session = requests.Session()

        # Set headers to match browser exactly
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Sec-Fetch-Dest': 'empty',
            'Sec-Fetch-Mode': 'cors',
            'Sec-Fetch-Site': 'same-site'
        })

        # URLs
        self.main_url = "https://electoralsearch.eci.gov.in/"
        self.base_url = "https://gateway-voters.eci.gov.in"
        self.captcha_url = f"{self.base_url}/api/v1/captcha-service/generateCaptcha"
        self.search_url = f"{self.base_url}/api/v1/elastic/search-by-epic-from-national-display"

        # Results storage
        self.results = []
        self.processed_voter_ids = set()
        self.output_file = os.path.abspath(r'AC_198_BOOTH_151_170.xlsx')
        self.batch_size = 1000
        self.batch_counter = 0
        self.unsaved_results = []

        # Field definitions
        self.exact_fieldnames = [
            'input_serial_number', 'partSerialNumber', 'input_voter_id', 'epicNumber',
            'fullName', 'fullNameL1', 'relativeFullName', 'relativeFullNameL1',
            'relationType', 'input_house_number', 'age', 'gender', 'input_is_deleted',
            'partNumber', 'partName', 'partNameL1', 'asmblyName', 'asmblyNameL1',
            'acNumber', 'input_section_info', 'sectionNo', 'psBuildingName',
            'psBuildingNameL1', 'input_main_town_village', 'input_ward_no',
            'input_post_office', 'input_police_station', 'input_block',
            'input_subdivision', 'input_pin_code', 'prlmntName', 'prlmntNameL1',
            'prlmntNo', 'districtValue', 'districtNo', 'districtValueL1',
            'stateName', 'stateNameL1', 'stateCd', 'createdDttm', 'modifiedDttm',
            'epicDatetime', 'status'
        ]

        # Initialize session by visiting main page
        print(f"Visiting main page to initialize session...")
        try:
            response = self.session.get(self.main_url, timeout=10)
            print(f"[DEBUG] Main page status: {response.status_code}")
            print(f"[DEBUG] Cookies after main page: {dict(self.session.cookies)}")

            if response.status_code == 200:
                print(f"✓ Session initialized")
                self.session.headers.update({
                    'Origin': 'https://electoralsearch.eci.gov.in',
                    'Referer': 'https://electoralsearch.eci.gov.in/'
                })
            else:
                print(f"⚠ Session init returned: {response.status_code}")
        except Exception as e:
            print(f"⚠ Session init error: {e}")

        print(f"Single Worker scraper initialized!")

    def get_captcha(self):
        """Fetch CAPTCHA image and ID"""
        try:
            print(f"[DEBUG] Fetching CAPTCHA from: {self.captcha_url}")

            # Set specific headers for CAPTCHA request
            captcha_headers = {
                'Accept': 'application/json, text/plain, */*',
                'Referer': 'https://electoralsearch.eci.gov.in/',
                'Origin': 'https://electoralsearch.eci.gov.in',
            }

            response = self.session.get(self.captcha_url, headers=captcha_headers, timeout=10)
            print(f"[DEBUG] CAPTCHA Status: {response.status_code}")

            if response.status_code == 200:
                data = response.json()
                print(f"[DEBUG] CAPTCHA Response keys: {data.keys()}")

                captcha_id = data.get('id')
                captcha_base64 = data.get('captcha', '')

                print(f"[DEBUG] CAPTCHA ID: {captcha_id}")
                print(f"[DEBUG] CAPTCHA base64 length: {len(captcha_base64)}")

                if captcha_base64.startswith('data:image'):
                    captcha_base64 = captcha_base64.split(',')[1]

                image_data = base64.b64decode(captcha_base64)
                image = Image.open(io.BytesIO(image_data))
                image_array = np.array(image)

                print(f"[DEBUG] CAPTCHA image shape: {image_array.shape}")
                print(f"[DEBUG] Cookies after CAPTCHA: {dict(self.session.cookies)}")
                return captcha_id, image_array
            else:
                print(f"[DEBUG] CAPTCHA API returned non-200: {response.status_code}")
                print(f"[DEBUG] Response: {response.text[:200]}")
                return None, None
        except Exception as e:
            print(f"[DEBUG] CAPTCHA Exception: {e}")
            import traceback
            traceback.print_exc()
            return None, None

    def search_voter(self, voter_id, captcha_id, captcha_text):
        """Search for voter"""
        try:
            # FIXED: Added isPortal and changed securityKey to "na"
            payload = {
                "isPortal": True,
                "epicNumber": voter_id,
                "captchaId": captcha_id,
                "captchaData": captcha_text,
                "securityKey": "na"
            }

            print(f"[DEBUG] Sending POST to: {self.search_url}")
            print(f"[DEBUG] Payload: {payload}")
            print(f"[DEBUG] Current cookies: {dict(self.session.cookies)}")

            # CRITICAL: These custom headers are REQUIRED by the API!
            # Note: Don't set Host manually, let requests handle it
            post_headers = {
                'Accept': 'application/json, text/plain, */*',
                'Accept-Language': 'en-US,en;q=0.9',
                'Cache-Control': 'no-cache',
                'Content-Type': 'application/json',
                'Origin': 'https://electoralsearch.eci.gov.in',
                'Pragma': 'no-cache',
                'Referer': 'https://electoralsearch.eci.gov.in/',
                'Sec-Fetch-Dest': 'empty',
                'Sec-Fetch-Mode': 'cors',
                'Sec-Fetch-Site': 'same-site',
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36',
                'sec-ch-ua': '"Google Chrome";v="141", "Not?A_Brand";v="8", "Chromium";v="141"',
                'sec-ch-ua-mobile': '?0',
                'sec-ch-ua-platform': '"Windows"',
                # THESE ARE THE CRITICAL HEADERS!
                'appName': 'ELECTORAL-SEARCH',
                'applicationName': 'ELECTORAL-SEARCH',
                'channelidobo': 'ELECTORAL-SEARCH'
            }

            # Try manual JSON encoding
            import json as json_lib
            payload_str = json_lib.dumps(payload, separators=(',', ':'))  # Compact JSON
            print(f"[DEBUG] JSON string: {payload_str}")
            print(f"[DEBUG] JSON length: {len(payload_str)}")

            # Make sure Content-Length matches
            post_headers['Content-Length'] = str(len(payload_str))

            response = self.session.post(
                self.search_url,
                data=payload_str,
                headers=post_headers,
                timeout=15
            )

            print(f"[DEBUG] Status Code: {response.status_code}")
            print(f"[DEBUG] Response Headers: {dict(response.headers)}")

            if response.status_code == 200:
                result = response.json()

                print(f"[DEBUG] Response Type: {type(result)}")
                print(f"[DEBUG] Response Content: {json.dumps(result, indent=2)[:1000]}")

                # Handle dict response
                if isinstance(result, dict):
                    message = str(result.get('message', '')).lower()
                    status_val = result.get('status', '')

                    print(f"[DEBUG] Status: '{status_val}', Message: '{message}'")

                    if status_val == 'FAILURE' or 'captcha' in message or 'wrong' in message:
                        print("[DEBUG] Detected WRONG_CAPTCHA")
                        return 'WRONG_CAPTCHA', None

                    if status_val == 'SUCCESS':
                        response_data = result.get('response', [])
                        print(f"[DEBUG] Response data length: {len(response_data) if response_data else 0}")
                        if not response_data or len(response_data) == 0:
                            print("[DEBUG] No result found (empty response)")
                            return 'NO_RESULT_FOUND', []
                        print(f"[DEBUG] SUCCESS with {len(response_data)} records")
                        return 'SUCCESS', response_data

                # Handle list response
                if isinstance(result, list):
                    print(f"[DEBUG] Got list with {len(result)} items")
                    if len(result) == 0:
                        return 'NO_RESULT_FOUND', []
                    return 'SUCCESS', result

                print("[DEBUG] Unknown response format, treating as NO_RESULT_FOUND")
                return 'NO_RESULT_FOUND', []
            else:
                print(f"[DEBUG] Non-200 status code: {response.status_code}")
                print(f"[DEBUG] Response text: {response.text[:500]}")
                return 'ERROR', None

        except Exception as e:
            print(f"[DEBUG] Exception in search_voter: {e}")
            import traceback
            traceback.print_exc()
            return 'ERROR', None

    def solve_captcha_unlimited_retry(self):
        """Unlimited CAPTCHA retry - exactly like Selenium version"""
        print(f"🔄 CAPTCHA solving (trying all attempts)...")
        attempt = 0

        while True:
            attempt += 1
            print(f"\n📌 Attempt #{attempt}...")
            try:
                # Get CAPTCHA
                captcha_id, captcha_image = self.get_captcha()
                if captcha_id is None or captcha_image is None:
                    print("✗ Failed to capture, retrying...")
                    time.sleep(0.2)
                    continue

                # Solve CAPTCHA
                solution, confidence = self.captcha_solver.solve_captcha(captcha_image)

                if not solution:
                    print("✗ No solution, retrying...")
                    time.sleep(0.2)
                    continue

                print(f"✓ Trying CAPTCHA: {solution}")
                time.sleep(0.3)

                # Search
                status, result = self.search_voter(self.current_voter_id, captcha_id, solution)

                print(f"[DEBUG] Search returned status: '{status}'")

                if status == 'WRONG_CAPTCHA':
                    print("✗ Wrong CAPTCHA, trying again...")
                    time.sleep(0.2)
                    continue
                elif status == 'NO_RESULT_FOUND':
                    print("ℹ No result found")
                    return 'NO_RESULT_FOUND'
                elif status == 'SUCCESS':
                    print("✅ SUCCESS!")
                    self.api_response = result
                    return 'SUCCESS'
                else:
                    print(f"✗ Error status (got '{status}'), retrying...")
                    time.sleep(0.3)
                    continue

            except Exception as e:
                print(f"✗ Exception in attempt: {e}")
                import traceback
                traceback.print_exc()
                time.sleep(0.3)
                continue

    def clean_unicode_string(self, value):
        if not isinstance(value, str):
            return str(value) if value is not None else ''
        try:
            if isinstance(value, bytes):
                value = value.decode('utf-8', errors='ignore')
            cleaned = ''.join(char for char in value if ord(char) >= 32 or char in ['\n', '\r', '\t'])
            cleaned = cleaned.encode('utf-8', errors='ignore').decode('utf-8')
            return cleaned.strip()
        except Exception:
            return str(value).encode('ascii', errors='ignore').decode('ascii').strip()

    def determine_status(self, input_record, response_data):
        is_deleted_value = str(input_record.get('is_deleted', '')).upper()
        input_serial_number = str(input_record.get('serial_number', '')).strip()

        if not response_data:
            if is_deleted_value == 'FALSE':
                return 'INVALID'
            elif is_deleted_value == 'TRUE':
                return 'ACTUAL_DELETED'
            else:
                return 'INVALID'
        else:
            if len(response_data) > 0:
                content = response_data[0].get('content', response_data[0])
                scraped_serial_number = str(content.get('partSerialNumber', '')).strip()

                if input_serial_number != scraped_serial_number:
                    return 'DUPLICATE'

                if is_deleted_value == 'FALSE':
                    return 'VALID'
                elif is_deleted_value == 'TRUE':
                    return 'NOT_DELETED'
                else:
                    return 'VALID'
            else:
                if is_deleted_value == 'FALSE':
                    return 'INVALID'
                elif is_deleted_value == 'TRUE':
                    return 'ACTUAL_DELETED'
                else:
                    return 'INVALID'

    def extract_data_from_response(self, response_data, input_record):
        try:
            base_record = {}
            for fieldname in self.exact_fieldnames:
                if fieldname.startswith('input_'):
                    original_col = fieldname[6:]
                    value = input_record.get(original_col, '')
                    base_record[fieldname] = self.clean_unicode_string(value)

            status = self.determine_status(input_record, response_data)

            if not response_data:
                base_record['status'] = status
                for fieldname in self.exact_fieldnames:
                    if not fieldname.startswith('input_') and fieldname != 'status':
                        base_record[fieldname] = ''
                return [base_record]

            all_records = []
            for voter_result in response_data:
                try:
                    content = voter_result.get('content', voter_result)
                    record = base_record.copy()

                    record.update({
                        'partSerialNumber': self.clean_unicode_string(content.get('partSerialNumber', '')),
                        'epicNumber': self.clean_unicode_string(content.get('epicNumber', '')),
                        'fullName': self.clean_unicode_string(content.get('fullName', '')),
                        'fullNameL1': self.clean_unicode_string(content.get('fullNameL1', '')),
                        'relativeFullName': self.clean_unicode_string(content.get('relativeFullName', '')),
                        'relativeFullNameL1': self.clean_unicode_string(content.get('relativeFullNameL1', '')),
                        'relationType': self.clean_unicode_string(content.get('relationType', '')),
                        'age': self.clean_unicode_string(content.get('age', '')),
                        'gender': self.clean_unicode_string(content.get('gender', '')),
                        'partNumber': self.clean_unicode_string(content.get('partNumber', '')),
                        'partName': self.clean_unicode_string(content.get('partName', '')),
                        'partNameL1': self.clean_unicode_string(content.get('partNameL1', '')),
                        'asmblyName': self.clean_unicode_string(content.get('asmblyName', '')),
                        'asmblyNameL1': self.clean_unicode_string(content.get('asmblyNameL1', '')),
                        'acNumber': self.clean_unicode_string(content.get('acNumber', '')),
                        'sectionNo': self.clean_unicode_string(content.get('sectionNo', '')),
                        'psBuildingName': self.clean_unicode_string(
                            content.get('psbuildingName', content.get('psBuildingName', ''))),
                        'psBuildingNameL1': self.clean_unicode_string(content.get('psBuildingNameL1', '')),
                        'prlmntName': self.clean_unicode_string(content.get('prlmntName', '')),
                        'prlmntNameL1': self.clean_unicode_string(content.get('prlmntNameL1', '')),
                        'prlmntNo': self.clean_unicode_string(content.get('prlmntNo', '')),
                        'districtValue': self.clean_unicode_string(content.get('districtValue', '')),
                        'districtNo': self.clean_unicode_string(content.get('districtNo', '')),
                        'districtValueL1': self.clean_unicode_string(content.get('districtValueL1', '')),
                        'stateName': self.clean_unicode_string(content.get('stateName', '')),
                        'stateNameL1': self.clean_unicode_string(content.get('stateNameL1', '')),
                        'stateCd': self.clean_unicode_string(content.get('stateCd', '')),
                        'createdDttm': self.clean_unicode_string(content.get('createdDttm', '')),
                        'modifiedDttm': self.clean_unicode_string(content.get('modifiedDttm', '')),
                        'epicDatetime': self.clean_unicode_string(content.get('epicDatetime', '')),
                        'status': status
                    })

                    for fieldname in self.exact_fieldnames:
                        if fieldname not in record:
                            record[fieldname] = ''

                    all_records.append(record)
                except Exception as e:
                    continue

            return all_records
        except Exception as e:
            base_record['status'] = self.determine_status(input_record, None)
            for fieldname in self.exact_fieldnames:
                if fieldname not in base_record:
                    base_record[fieldname] = ''
            return [base_record]

    def create_failed_record(self, input_record):
        failed_record = {}
        for fieldname in self.exact_fieldnames:
            if fieldname.startswith('input_'):
                original_col = fieldname[6:]
                value = input_record.get(original_col, '')
                failed_record[fieldname] = self.clean_unicode_string(value)
        status = self.determine_status(input_record, None)
        failed_record['status'] = status
        for fieldname in self.exact_fieldnames:
            if not fieldname.startswith('input_') and fieldname != 'status':
                failed_record[fieldname] = ''
        return failed_record

    def enter_voter_id_and_solve_captcha(self, voter_id):
        try:
            voter_id_str = str(voter_id).strip()
            if voter_id_str in ['voter_id', '', 'nan', 'None']:
                return 'INVALID_INPUT'

            self.current_voter_id = voter_id_str
            print(f"✓ Entered: {voter_id_str}")

            search_result = self.solve_captcha_unlimited_retry()
            if search_result == 'SUCCESS':
                return 'SUCCESS'
            elif search_result == 'NO_RESULT_FOUND':
                return 'NO_RESULT_FOUND'
            else:
                return 'SEARCH_FAILED'

        except Exception as e:
            return 'EXCEPTION_ERROR'

    def process_single_voter(self, record):
        try:
            voter_id = record.get('voter_id')
            if not voter_id:
                return False

            print(f"\n{'=' * 60}")
            print(f"🎯 {voter_id}")
            if 'name' in record:
                print(f"👤 {record.get('name', 'N/A')}")
            print(f"{'=' * 60}")

            search_status = self.enter_voter_id_and_solve_captcha(voter_id)

            if search_status == 'SUCCESS':
                response_data = self.api_response
                extracted_records = self.extract_data_from_response(response_data, record)
                if extracted_records:
                    self.results.extend(extracted_records)
                    self.unsaved_results.extend(extracted_records)
                else:
                    failed_record = self.create_failed_record(record)
                    self.results.append(failed_record)
                    self.unsaved_results.append(failed_record)
            else:
                failed_record = self.create_failed_record(record)
                self.results.append(failed_record)
                self.unsaved_results.append(failed_record)

            self.processed_voter_ids.add(str(voter_id))
            self.batch_counter += 1

            if self.batch_counter >= self.batch_size:
                save_success = self.save_results_to_excel()
                if save_success:
                    self.batch_counter = 0
                    self.unsaved_results = []

            return True
        except Exception as e:
            return False

    def save_results_to_excel(self):
        try:
            if not self.results:
                return False

            df_data = []
            for row in self.results:
                filtered_row = {}
                for field in self.exact_fieldnames:
                    value = row.get(field, '')
                    filtered_row[field] = self.clean_unicode_string(value)
                df_data.append(filtered_row)

            df = pd.DataFrame(df_data, columns=self.exact_fieldnames)

            try:
                try:
                    import xlsxwriter
                    with pd.ExcelWriter(self.output_file, engine='xlsxwriter',
                                        options={'strings_to_unicode': True}) as writer:
                        df.to_excel(writer, index=False, sheet_name='Electoral_Data')
                except ImportError:
                    raise Exception("xlsxwriter not available")
            except Exception as e1:
                try:
                    with pd.ExcelWriter(self.output_file, engine='openpyxl') as writer:
                        df.to_excel(writer, index=False, sheet_name='Electoral_Data')
                except Exception as e2:
                    try:
                        df.to_excel(self.output_file, index=False, engine='openpyxl')
                    except Exception as e3:
                        csv_file = self.output_file.replace('.xlsx', '.csv')
                        df.to_csv(csv_file, index=False, encoding='utf-8-sig')
                        return True

            print(f"💾 Saved {len(self.results)} records")
            return True
        except Exception as e:
            try:
                if hasattr(self, 'results') and self.results:
                    csv_file = self.output_file.replace('.xlsx', '_emergency_backup.csv')
                    df = pd.DataFrame(self.results)
                    df.to_csv(csv_file, index=False, encoding='utf-8-sig')
                    return True
            except:
                pass
            return False

    def load_existing_results(self):
        try:
            if os.path.exists(self.output_file):
                existing_df = pd.read_excel(self.output_file)
                if not existing_df.empty:
                    self.results = existing_df.to_dict('records')
                    if 'input_voter_id' in existing_df.columns:
                        self.processed_voter_ids = set(existing_df['input_voter_id'].astype(str))
                    print(f"📂 RESUME: {len(self.processed_voter_ids)} processed")
                    return True
            print(f"🆕 Starting fresh")
            return False
        except:
            return False

    def force_save_batch(self):
        if self.unsaved_results:
            save_success = self.save_results_to_excel()
            if save_success:
                self.unsaved_results = []
                self.batch_counter = 0
            return save_success
        return True

    def run_scraping(self, excel_file):
        try:
            print(f"\n{'=' * 70}")
            print(f"🚀 PROCESSING STARTED")
            print(f"{'=' * 70}")

            self.load_existing_results()

            try:
                df = pd.read_excel(excel_file)
                print(f"📄 Loaded {len(df)} rows")

                all_records = df.to_dict('records')
                pending_records = []
                for record in all_records:
                    voter_id = str(record.get('voter_id', ''))
                    if voter_id and voter_id not in self.processed_voter_ids:
                        pending_records.append(record)

                print(f"⏳ Pending: {len(pending_records)}")
            except Exception as e:
                print(f"✗ Error reading Excel: {e}")
                return

            if len(pending_records) == 0:
                print(f"✓ ALL PROCESSED!")
                return

            valid_count = 0
            invalid_count = 0
            actual_deleted_count = 0
            not_deleted_count = 0
            duplicate_count = 0

            for i, voter_record in enumerate(pending_records, 1):
                voter_id = voter_record.get('voter_id')
                print(f"\n📍 {i}/{len(pending_records)} - {voter_id}")

                if str(voter_id) in self.processed_voter_ids:
                    continue

                try:
                    result = self.process_single_voter(voter_record)
                    if result:
                        latest_record = self.results[-1] if self.results else {}
                        status = latest_record.get('status', '')

                        if status == 'VALID':
                            valid_count += 1
                        elif status == 'INVALID':
                            invalid_count += 1
                        elif status == 'ACTUAL_DELETED':
                            actual_deleted_count += 1
                        elif status == 'NOT_DELETED':
                            not_deleted_count += 1
                        elif status == 'DUPLICATE':
                            duplicate_count += 1
                except Exception as e:
                    continue

            print(f"\n{'=' * 70}")
            print(f"✅ VALID: {valid_count}")
            print(f"❌ INVALID: {invalid_count}")
            print(f"🗑️ ACTUAL_DELETED: {actual_deleted_count}")
            print(f"⚠️ NOT_DELETED: {not_deleted_count}")
            print(f"🔄 DUPLICATE: {duplicate_count}")
            print(f"{'=' * 70}\n")

        except Exception as e:
            import traceback
            traceback.print_exc()
        finally:
            self.force_save_batch()


if __name__ == "__main__":
    excel_file = r"/workspaces/angel/merged_all_files_151_170.xlsx"
    captcha_model_path = r"/workspaces/angel/aakash_final_200.keras"

    if not os.path.exists(captcha_model_path):
        print(f"✗ Model not found")
        exit(1)

    if not os.path.exists(excel_file):
        print(f"✗ Excel not found")
        exit(1)

    scraper = RequestsElectoralScraper(captcha_model_path)

    try:
        scraper.run_scraping(excel_file)
    except KeyboardInterrupt:
        print("\n⚠️ Interrupted")
        scraper.force_save_batch()
    except Exception as e:
        print(f"✗ Error: {e}")
        scraper.force_save_batch()
    finally:
        print("Done!")
