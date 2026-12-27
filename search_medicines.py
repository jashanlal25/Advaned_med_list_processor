import os
import json
from bs4 import BeautifulSoup
try:
    import PyPDF2
except ImportError:
    PyPDF2 = None
import re

class MedicineSearcher:
    def __init__(self):
        self.lists_data = []

    def extract_company_and_discount_from_html(self, file_path):
        """Extract company name and potentially discount from the top of HTML files"""
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as file:
            html_content = file.read()

        soup = BeautifulSoup(html_content, "html.parser")

        # Try to extract company name from various possible locations
        company_name = None

        # 1. Check JavaScript variables that might contain shop title
        import re
        js_title_pattern = r'var\s+(?:TITLETOTO|shopTitle)\s*=\s*["\']([^"\']+)["\']'
        js_matches = re.findall(js_title_pattern, html_content, re.IGNORECASE)
        if js_matches:
            # Take the first match which is likely the main title
            company_name = js_matches[0].strip()
            if company_name and company_name.lower() not in ['offer list', '']:  # Exclude common generic titles
                return company_name

        # 2. Check for elements with specific class names that suggest shop names
        for element in soup.find_all(['h1', 'h2', 'h3'], class_=re.compile(r'shop', re.I)):
            text = element.get_text().strip()
            if text and 'shop' not in text.lower() and 'list' not in text.lower():
                company_name = text
                return company_name

        # 3. Check title tag
        title_tag = soup.find('title')
        if title_tag:
            title_text = title_tag.get_text().strip()
            # Only use title if it contains shop-related keywords
            if any(keyword in title_text.lower() for keyword in ['offer list', 'list']):
                # Look for the actual shop name elsewhere if title is generic
                pass
            else:
                company_name = title_text

        # 4. Check for common headings that might contain company info
        if not company_name:
            # Look in first 20 heading tags to prioritize early content
            first_h_tags = soup.find_all(['h1', 'h2', 'h3'])[:20]  # Check first 20 heading tags
            for tag in first_h_tags:
                text = tag.get_text().strip()
                # Look for specific patterns that suggest shop names
                # First check if this text contains shop-related keywords and skip design/developed tags
                text_lower = text.lower().replace("'", "").replace('"', "")  # Remove quotes for matching
                if ('design' in text_lower or 'developed' in text_lower or
                    ('by' in text_lower and len(text.split()) <= 4)):  # Likely "Design By X" or "Developed By X"
                    continue
                elif (any(keyword in text_lower for keyword in ['medicos', 'impex', 'pharma', 'pharmacy', 'dealer', 'medical', 'chemist'])
                    and len(text) > 3 and 'list' not in text_lower):
                    company_name = text
                    break

        # 5. Check for common heading elements that might contain shop information
        if not company_name:
            # Look in the beginning of the document for shop-related elements
            first_elements = soup.find_all(['h1', 'h2', 'h3', 'h4', 'div', 'td', 'th', 'p', 'center'])[:20]  # First 20 elements
            for element in first_elements:
                text = element.get_text().strip()
                # Look for text that contains "medicos", "impex", or other shop indicators
                if (any(keyword in text.lower() for keyword in ['medicos', 'impex', 'pharma', 'pharmacy', 'dealer', 'medical', 'chemist'])
                    and len(text) > 3 and 'list' not in text.lower()
                    and 'developed' not in text.lower() and 'design' not in text.lower()):
                    company_name = text
                    break

        # 6. Check for company name in heading elements with specific patterns
        if not company_name:
            for element in soup.find_all(['div', 'td', 'th', 'p', 'center']):
                text = element.get_text().strip()
                if any(keyword in text.lower() for keyword in ['shop', 'company', 'business', 'store', 'trading as']):
                    # Extract the company name from this context
                    if ':' in text:
                        extracted_name = text.split(':')[1].strip()
                        if len(extracted_name) > 3 and not extracted_name.isdigit():
                            company_name = extracted_name
                            break
                    else:
                        # Might be a direct mention
                        siblings = element.find_next_siblings(['div', 'td', 'th', 'p'], limit=3)
                        for sibling in siblings:
                            sibling_text = sibling.get_text().strip()
                            if (sibling_text and 'medicos' in sibling_text.lower() or 'impex' in sibling_text.lower()
                                or 'pharma' in sibling_text.lower() or 'pharmacy' in sibling_text.lower()
                                and len(sibling_text) > 3):
                                company_name = sibling_text
                                break

        return company_name or os.path.basename(file_path)

    def extract_medicines_from_html(self, file_path):
        """Extract medicine rows from known and unfamiliar supplier HTML layouts."""
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as file:
            html_content = file.read()

        soup = BeautifulSoup(html_content, "html.parser")
        medicines = []

        # Preserve structured fields from the current encoded/new format.
        for item in soup.find_all("tr", class_="item-row"):
            name = (item.get('data-name', '').strip()
                    or (item.find('td', class_='cell-name').get_text(" ", strip=True)
                        if item.find('td', class_='cell-name') else ''))
            if not name:
                continue
            disc_raw = item.get('data-disc', '').strip()
            bonus = item.get('data-bonus', '').strip()
            try:
                disc_num = float(disc_raw) if disc_raw else 0.0
            except ValueError:
                disc_num = 0.0
            # A zero discount is still a real discount value; never replace it
            # with a bonus scheme such as 10+1.
            discount = f"{disc_num:.2f}%" if disc_raw else "0.00%"
            medicines.append({
                'name': name.title(),
                'discount': discount,
                'code': item.get('data-code', '').strip(),
                'tp': item.get('data-tp', '').strip(),
                'bonus': bonus,
                'tax': item.get('data-tax', '').strip(),
                'raw_data': str(item)
            })

        # Legacy item rows: identify the medicine name, percentage and offer
        # fields without assuming every supplier has exactly four cells.
        for item in soup.find_all("tr", class_="item"):
            columns = item.find_all(["td", "th"], recursive=False)
            values = [col.get_text(" ", strip=True) for col in columns]
            if len(values) < 3:
                continue
            name_idx = next((i for i, value in enumerate(values)
                             if len(value) >= 3 and any(ch.isalpha() for ch in value)
                             and not re.fullmatch(r"[A-Za-z]{0,3}[-/]?\\d{2,}[A-Za-z0-9/-]*", value)), None)
            if name_idx is None:
                continue
            name = values[name_idx]
            code = values[0] if name_idx > 0 else ""
            bonus = next((v for v in values if re.search(r"\\b\\d+\\s*\\+\\s*\\d+\\b", v)), "")
            discount = next((v for v in values if "%" in v), "")
            numeric = [v for i, v in enumerate(values)
                       if i > name_idx and re.fullmatch(r"(?:Rs\\.?\\s*)?[\\d,]+(?:\\.\\d+)?", v, re.I)]
            tp = numeric[-2] if len(numeric) > 1 else (numeric[0] if numeric else "")
            tax = numeric[-1] if len(numeric) > 1 else ""
            medicines.append({
                'name': name.title(), 'discount': discount, 'code': code,
                'tp': tp, 'bonus': bonus, 'tax': tax, 'raw_data': str(item)
            })

        # Scan all other table layouts, including pages mixing old and new
        # markup. The generic extractor deliberately ignores recognized item
        # rows, so specialized results above remain authoritative.
        try:
            from medicine_html_extractor import extract_generic_medicine_rows
            generic_rows, _diagnostics = extract_generic_medicine_rows(html_content)
            known = {(str(row.get('name', '')).strip().casefold(),
                      str(row.get('code', '')).strip().casefold()) for row in medicines}
            for row in generic_rows:
                key = (str(row.get('name', '')).strip().casefold(),
                       str(row.get('code', '')).strip().casefold())
                if key in known:
                    continue
                medicines.append({
                    'name': str(row.get('name', '')).title(),
                    'discount': row.get('discount') or "0.00%",
                    'code': row.get('code', ''),
                    'tp': row.get('tp', ''),
                    'bonus': row.get('bonus', ''),
                    'tax': row.get('tax', ''),
                    'raw_data': row.get('raw_data', '')
                })
                known.add(key)
        except Exception:
            pass

        return medicines

    def extract_company_and_discount_from_text(self, file_path):
        """Extract company name from the top of text files"""
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as file:
            lines = file.readlines()

        # Look at the first few lines for company information
        for i, line in enumerate(lines[:10]):  # Check first 10 lines
            text = line.strip()
            if any(keyword in text.lower() for keyword in ['pharma', 'pharmacy', 'dealer', 'medical', 'chemist', 'shop', 'company']):
                if ':' in text:
                    return text.split(':')[1].strip()
                else:
                    return text
            if text and not text.startswith('#') and not text.startswith('→'):  # Skip comments and special markers
                # If it looks like a header, return it
                if any(keyword in text.lower() for keyword in ['list', 'offer', 'stock', 'price']):
                    return text

        return os.path.basename(file_path)

    def extract_medicines_from_text(self, file_path):
        """Extract medicines from text file"""
        medicines = []
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as file:
            content = file.read()

        # Look for the pattern: medicine_name----- discount%
        lines = content.split('\n')
        for line in lines:
            if '-----' in line:
                parts = line.split('-----')
                if len(parts) >= 2:
                    medicine_name = parts[0].strip().title()
                    discount = parts[1].strip().rstrip(',')
                    medicines.append({
                        'name': medicine_name,
                        'discount': discount,
                        'raw_data': line
                    })

        return medicines

    def extract_company_and_discount_from_pdf(self, file_path):
        """Extract company name from the top of PDF files"""
        if PyPDF2 is None:
            print("PyPDF2 not available, skipping PDF processing")
            return os.path.basename(file_path)

        try:
            with open(file_path, 'rb') as file:
                pdf_reader = PyPDF2.PdfReader(file)
                # Extract text from first few pages
                text = ""
                for i in range(min(len(pdf_reader.pages), 2)):  # Check first 2 pages
                    text += pdf_reader.pages[i].extract_text()

                # Look at first few lines for company information
                lines = text.split('\n')
                for line in lines[:20]:  # Check first 20 lines
                    if any(keyword in line.lower() for keyword in ['pharma', 'pharmacy', 'dealer', 'medical', 'chemist', 'shop', 'company']):
                        if ':' in line:
                            return line.split(':')[1].strip()
                        else:
                            return line.strip()
        except Exception as e:
            print(f"Error reading PDF {file_path}: {str(e)}")

        return os.path.basename(file_path)

    def extract_medicines_from_pdf(self, file_path):
        """Extract medicines from PDF file"""
        medicines = []

        if PyPDF2 is None:
            print("PyPDF2 not available, skipping PDF processing")
            return medicines

        try:
            with open(file_path, 'rb') as file:
                pdf_reader = PyPDF2.PdfReader(file)
                text = ""
                for page in pdf_reader.pages:
                    text += page.extract_text()

                # Look for medicine patterns in the text
                # This is a simple approach - could be enhanced based on actual PDF structure
                lines = text.split('\n')
                for line in lines:
                    # Look for potential medicine entries
                    if '-----' in line:
                        parts = line.split('-----')
                        if len(parts) >= 2:
                            medicine_name = parts[0].strip().title()
                            discount = parts[1].strip().rstrip(',')
                            medicines.append({
                                'name': medicine_name,
                                'discount': discount,
                                'raw_data': line
                            })
                    elif re.search(r'[A-Z][a-z]+\d+', line) or re.search(r'\d+[A-Z][a-z]+', line):
                        # Simple pattern detection for medicine names with numbers
                        medicines.append({
                            'name': line.strip(),
                            'discount': 'N/A',
                            'raw_data': line
                        })
        except Exception as e:
            print(f"Error reading PDF {file_path}: {str(e)}")

        return medicines

    def get_shop_name_from_file(self, file_path):
        """Extract shop name from file content or filename"""
        file_ext = os.path.splitext(file_path)[1].lower()

        # Use format-specific extraction methods
        if file_ext in ['.htm', '.html']:
            return self.extract_company_and_discount_from_html(file_path)
        elif file_ext in ['.txt', '.text']:
            return self.extract_company_and_discount_from_text(file_path)
        elif file_ext in ['.pdf']:
            return self.extract_company_and_discount_from_pdf(file_path)
        else:
            # Fallback to filename
            return os.path.basename(file_path)

    def process_file(self, file_path):
        """Process a single file and extract medicines"""
        file_ext = os.path.splitext(file_path)[1].lower()

        if file_ext in ['.htm', '.html']:
            medicines = self.extract_medicines_from_html(file_path)
        elif file_ext in ['.txt', '.text']:
            medicines = self.extract_medicines_from_text(file_path)
        elif file_ext in ['.pdf']:
            medicines = self.extract_medicines_from_pdf(file_path)
        else:
            return []

        # Get shop name for this file
        shop_name = self.get_shop_name_from_file(file_path)

        # Add shop name to each medicine entry
        for med in medicines:
            med['shop'] = shop_name
            med['file_path'] = file_path

        return medicines

    def search_medicines(self, file_paths, search_terms):
        """Search for medicines across all provided files"""
        all_medicines = []

        # Process all files
        for file_path in file_paths:
            try:
                medicines = self.process_file(file_path)
                all_medicines.extend(medicines)
            except Exception as e:
                print(f"Error processing file {file_path}: {str(e)}")

        # Common form prefixes that appear in orders but not in medicine names
        _FORM_PREFIXES = {'tab', 'cap', 'syp', 'inj', 'susp', 'oint', 'drop', 'drops',
                          'cream', 'gel', 'sachet', 'sachets', 'lotion', 'spray'}

        def _normalize(s):
            """Lowercase, remove spaces — used for no-space matching like 'Calamox625'."""
            return re.sub(r'\s+', '', s.lower())

        def _clean_term(t):
            """Strip leading/trailing form prefixes from a search term."""
            words = t.lower().split()
            # strip leading prefix (e.g. "Tab jardin D" → "jardin D")
            while words and words[0] in _FORM_PREFIXES:
                words = words[1:]
            # strip trailing prefix (e.g. "Arinac Syp" → "Arinac")
            while words and words[-1] in _FORM_PREFIXES:
                words = words[:-1]
            return ' '.join(words)

        # Search for the requested medicines with improved algorithm
        results = []
        for term in search_terms:
            term_lower = term.lower().strip()
            found_medicines = []

            cleaned = _clean_term(term_lower)           # strip form prefixes
            norm_term = _normalize(cleaned)              # no-space version
            search_words = [w for w in cleaned.split() if w]

            for med in all_medicines:
                med_name_lower = med['name'].lower()
                norm_med = _normalize(med_name_lower)
                med_words = med_name_lower.split()

                # 1. Exact match
                if term_lower == med_name_lower or cleaned == med_name_lower:
                    found_medicines.append(med)
                    continue

                # 2. No-space match: "Calamox625" matches "calamox 625 tab"
                if len(norm_term) >= 4 and norm_term in norm_med:
                    found_medicines.append(med)
                    continue

                # 3. All cleaned words appear in medicine name
                if search_words and all(
                    any(sw in mw for mw in med_words) or sw in med_name_lower
                    for sw in search_words if len(sw) >= 3
                ):
                    found_medicines.append(med)
                    continue

                # 4. Alpha-core match: strip digits, match base drug name
                # e.g. "Candreal 100tab" → "candreal" found in "candreal200tab"
                alpha_parts = [p for p in re.findall(r'[a-z]{5,}', norm_term)
                               if p not in _FORM_PREFIXES]
                if alpha_parts and all(p in norm_med for p in alpha_parts):
                    found_medicines.append(med)
                    continue

            # Add this search term and its results
            results.append({
                'search_term': term,
                'matches': found_medicines
            })

        return results

# Example usage
if __name__ == "__main__":
    searcher = MedicineSearcher()

    # Example:
    # file_paths = ['file1.html', 'file2.txt', 'file3.pdf']
    # search_terms = ['azomax 500', 'caflam', 'collapep']
    # results = searcher.search_medicines(file_paths, search_terms)
    # print(json.dumps(results, indent=2))