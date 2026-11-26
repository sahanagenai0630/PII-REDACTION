"""Sentence pools per language. `{KEY}` marks a slot; the generator fills it and records offsets.

Slot keys (digits allow two of the same type in one letter):
  PII  : NAME, NAME2, ADDRESS, DOB, PAN, AADHAAR, IFSC, PHONE, UPI, IBAN, TAXID, NIR, DNI,
         CARD, CARD4, EMAIL, ACCT, ACCT4, POLICY, CLAIM
  decoy: AMOUNT, DATE, ORDER, REF, TXN  (look like data, are NOT personal data, never gold)
  HON  : honorific inserted before a name (not part of the gold span)

Every language has the same pool names, so the assembler is language-agnostic.
"""

from __future__ import annotations

POOLS: dict[str, dict[str, list[str]]] = {}

# ------------------------------------------------------------------ English (India context)
POOLS["en"] = {
    "open": ["Dear Sir/Madam,", "Dear Customer Care Team,", "To the Branch Manager,", "Hello team,", "Respected Sir,"],
    "intro": [
        "I am {HON}{NAME}, and I hold a savings account with your bank (account no. {ACCT}).",
        "My name is {HON}{NAME} and I am writing about my account ending {ACCT4}.",
        "This is {HON}{NAME}, customer since 2014, a/c XX{ACCT4}.",
        "I, {HON}{NAME}, am the policy holder of policy {POLICY}.",
    ],
    "ids": [
        "For verification, my PAN is {PAN} and my Aadhaar number is {AADHAAR}.",
        "My PAN: {PAN}.",
        "Aadhaar: {AADHAAR}",
        "My date of birth is {DOB}.",
        "DOB {DOB}, PAN {PAN}.",
        "The branch IFSC is {IFSC}.",
        "Please refund to my UPI ID {UPI}.",
        "The transaction was on my card ending {CARD4}.",
        "My credit card number is {CARD}.",
        "The claim reference is {CLAIM}.",
        "My policy number is {POLICY}.",
        "Kindly credit account {ACCT} (IFSC {IFSC}).",
    ],
    "complaint": [
        "An amount of Rs {AMOUNT} was debited on {DATE} without my consent.",
        "I have been charged Rs {AMOUNT} twice for order {ORDER}.",
        "Transaction reference {TXN} shows as failed but the money was deducted.",
        "This is the third time I am raising this issue; my earlier ticket {REF} was closed without a fix.",
    ],
    "claim": [
        "I wish to file a claim for hospitalisation from {DATE}; the bill amount is Rs {AMOUNT}.",
        "My car was damaged on {DATE} and the repair estimate is Rs {AMOUNT}.",
        "Please update the status of claim {CLAIM} filed on {DATE}.",
    ],
    "update": [
        "Please update my address to {ADDRESS}.",
        "I have moved; my new address is {ADDRESS}.",
        "Kindly change my registered mobile number to {PHONE}.",
        "Please update my email to {EMAIL}.",
    ],
    "dispute": [
        "I dispute a charge of Rs {AMOUNT} dated {DATE} on my card {CARD}.",
        "I do not recognise the transaction {TXN} of Rs {AMOUNT} on card ending {CARD4}.",
    ],
    "third": [
        "My wife {NAME2} is the nominee on this account.",
        "Please also inform my son {NAME2} on the same number.",
        "My father, {HON}{NAME2}, is the joint holder.",
        "My nominee is {NAME2} (relationship: spouse).",
    ],
    "contact": [
        "You can reach me on {PHONE} or at {EMAIL}.",
        "Contact: {PHONE}",
        "Please call me on {PHONE}.",
        "Mail me at {EMAIL}.",
    ],
    "close": [
        "Regards,\n{NAME}\n{PHONE}",
        "Thanks and regards,\n{HON}{NAME}",
        "Yours faithfully,\n{NAME}\n{ADDRESS}",
        "Sincerely,\n{NAME}",
    ],
    "chat": [
        "hi my card ending {CARD4} got blocked, pls help. pan {PAN}",
        "need refund to {UPI} asap, amount {AMOUNT}",
        "hello this is {NAME}, call me on {PHONE}",
        "my aadhaar is {AADHAAR} why kyc pending",
    ],
    "fwd": ["---------- Forwarded message ---------\nFrom: {NAME} <{EMAIL}>\nDate: {DATE}\nSubject: Re: Request\n"],
    "quote": [
        "On {DATE}, Customer Care wrote:\n> Dear customer, please share your registered mobile number and PAN.\n> Ticket {REF}"
    ],
}

# ------------------------------------------------------------------ Hindi (Devanagari)
POOLS["hi"] = {
    "open": ["महोदय,", "प्रिय ग्राहक सेवा टीम,", "सेवा में, शाखा प्रबंधक", "नमस्ते,"],
    "intro": [
        "मेरा नाम {HON}{NAME} है और मेरा आपके बैंक में बचत खाता ({ACCT}) है।",
        "मैं {HON}{NAME}, खाता संख्या XX{ACCT4} के बारे में लिख रहा हूँ।",
        "मैं {HON}{NAME}, पॉलिसी {POLICY} का धारक हूँ।",
    ],
    "ids": [
        "सत्यापन के लिए मेरा पैन {PAN} और आधार संख्या {AADHAAR} है।",
        "पैन: {PAN}",
        "आधार: {AADHAAR}",
        "मेरी जन्म तिथि {DOB} है।",
        "शाखा का IFSC {IFSC} है।",
        "कृपया मेरी UPI आईडी {UPI} पर पैसे वापस करें।",
        "यह लेनदेन मेरे कार्ड {CARD} से हुआ।",
        "दावा संख्या {CLAIM} है।",
        "मेरी पॉलिसी संख्या {POLICY} है।",
    ],
    "complaint": [
        "{DATE} को मेरी सहमति के बिना ₹{AMOUNT} काट लिए गए।",
        "ऑर्डर {ORDER} के लिए मुझसे दो बार ₹{AMOUNT} लिए गए।",
        "लेनदेन संदर्भ {TXN} विफल दिखा रहा है लेकिन पैसा कट गया।",
    ],
    "claim": [
        "{DATE} से अस्पताल में भर्ती के लिए मैं दावा करना चाहता हूँ, बिल ₹{AMOUNT} है।",
        "कृपया दावा {CLAIM} की स्थिति बताएं।",
    ],
    "update": [
        "कृपया मेरा पता बदलकर {ADDRESS} कर दें।",
        "मेरा नया मोबाइल नंबर {PHONE} है।",
        "मेरा ईमेल {EMAIL} अपडेट करें।",
    ],
    "dispute": ["मैं {DATE} के ₹{AMOUNT} के शुल्क पर आपत्ति करता हूँ, कार्ड {CARD}।"],
    "third": [
        "मेरी पत्नी {NAME2} इस खाते की नामिनी हैं।",
        "मेरे पिता {HON}{NAME2} संयुक्त खाताधारक हैं।",
    ],
    "contact": ["मुझसे {PHONE} पर या {EMAIL} पर संपर्क करें।", "संपर्क: {PHONE}"],
    "close": ["धन्यवाद,\n{NAME}\n{PHONE}", "भवदीय,\n{HON}{NAME}", "सादर,\n{NAME}\n{ADDRESS}"],
    "chat": ["नमस्ते, मेरा कार्ड ब्लॉक हो गया, पैन {PAN}", "मेरा आधार {AADHAAR} है, KYC क्यों पेंडिंग है"],
    "fwd": ["---------- अग्रेषित संदेश ---------\nप्रेषक: {NAME} <{EMAIL}>\nदिनांक: {DATE}\n"],
    "quote": ["{DATE} को ग्राहक सेवा ने लिखा:\n> कृपया अपना पंजीकृत मोबाइल नंबर बताएं।\n> टिकट {REF}"],
}

# ------------------------------------------------------------------ Hinglish (romanised Hindi)
POOLS["hi-Latn"] = {
    "open": ["Namaste sir,", "Hello team,", "Respected sir/madam,", "Hi,"],
    "intro": [
        "Mera naam {HON}{NAME} hai aur mera aapke bank mein savings account {ACCT} hai.",
        "Main {HON}{NAME} bol raha hoon, account ending {ACCT4} ke baare mein.",
        "Main {HON}{NAME}, policy {POLICY} ka holder hoon.",
    ],
    "ids": [
        "Verification ke liye mera PAN {PAN} hai aur Aadhaar {AADHAAR} hai.",
        "PAN: {PAN}",
        "mera aadhaar no {AADHAAR} hai",
        "Meri date of birth {DOB} hai.",
        "Branch ka IFSC {IFSC} hai.",
        "Refund meri UPI ID {UPI} pe kar dijiye.",
        "Ye transaction mere card ending {CARD4} se hua.",
        "Claim number {CLAIM} hai.",
        "Policy no {POLICY} hai.",
    ],
    "complaint": [
        "{DATE} ko bina meri permission ke Rs {AMOUNT} kat gaye.",
        "Order {ORDER} ke liye mujhse do baar Rs {AMOUNT} charge hua.",
        "Txn ref {TXN} failed dikha raha hai par paisa cut gaya.",
    ],
    "claim": [
        "{DATE} se hospital mein admit tha, claim karna hai, bill Rs {AMOUNT} ka hai.",
        "Claim {CLAIM} ka status kya hai please batayein.",
    ],
    "update": [
        "Mera address change karke {ADDRESS} kar dijiye.",
        "Mera naya mobile number {PHONE} hai.",
        "Email update kar do: {EMAIL}",
    ],
    "dispute": ["Card {CARD} pe {DATE} ka Rs {AMOUNT} ka charge maine nahi kiya."],
    "third": [
        "Meri patni {NAME2} ji is account ki nominee hain.",
        "Mere bete {NAME2} ko bhi isi number pe call karein.",
        "Mere papa {HON}{NAME2} joint holder hain.",
    ],
    "contact": ["Mujhe {PHONE} pe call karein ya {EMAIL} pe mail karein.", "Contact: {PHONE}"],
    "close": ["Dhanyavaad,\n{NAME}\n{PHONE}", "Thanks,\n{HON}{NAME}", "Regards,\n{NAME}\n{ADDRESS}"],
    "chat": [
        "bhai mera card block ho gaya, pan {PAN} hai",
        "aadhaar {AADHAAR} hai kyc kyu pending hai",
        "refund {UPI} pe bhejo jaldi",
    ],
    "fwd": ["---------- Forwarded message ---------\nFrom: {NAME} <{EMAIL}>\nDate: {DATE}\n"],
    "quote": [
        "{DATE} ko Customer Care ne likha:\n> Apna registered mobile number aur PAN share karein.\n> Ticket {REF}"
    ],
}

# ------------------------------------------------------------------ German
POOLS["de"] = {
    "open": ["Sehr geehrte Damen und Herren,", "Guten Tag,", "Hallo Kundenservice,"],
    "intro": [
        "mein Name ist {HON}{NAME}, ich bin Kunde mit dem Konto {IBAN}.",
        "ich, {HON}{NAME}, schreibe Ihnen bezüglich meiner Police {POLICY}.",
        "hier schreibt {HON}{NAME} wegen meines Kontos mit der Endung {ACCT4}.",
    ],
    "ids": [
        "Meine Steuer-ID lautet {TAXID}.",
        "Mein Geburtsdatum ist der {DOB}.",
        "Bitte überweisen Sie den Betrag auf IBAN {IBAN}.",
        "Die Zahlung erfolgte mit meiner Karte {CARD}.",
        "Die Schadennummer lautet {CLAIM}.",
        "Versicherungsnummer: {POLICY}",
        "Geboren am {DOB}.",
    ],
    "complaint": [
        "Am {DATE} wurden ohne meine Zustimmung {AMOUNT} EUR abgebucht.",
        "Für die Bestellung {ORDER} wurde ich zweimal mit {AMOUNT} EUR belastet.",
        "Mein früheres Ticket {REF} wurde ohne Lösung geschlossen.",
    ],
    "claim": [
        "Ich möchte einen Schaden vom {DATE} melden, die Reparatur kostet {AMOUNT} EUR.",
        "Bitte teilen Sie mir den Stand zum Schaden {CLAIM} mit.",
    ],
    "update": [
        "Bitte ändern Sie meine Adresse in {ADDRESS}.",
        "Meine neue Telefonnummer ist {PHONE}.",
        "Meine neue E-Mail-Adresse lautet {EMAIL}.",
    ],
    "dispute": ["Ich widerspreche der Belastung über {AMOUNT} EUR vom {DATE} auf meiner Karte mit Endung {CARD4}."],
    "third": [
        "Meine Frau {NAME2} ist Mitversicherte.",
        "Bitte informieren Sie auch meinen Sohn {NAME2}.",
        "Bezugsberechtigt ist {HON}{NAME2}.",
    ],
    "contact": ["Sie erreichen mich unter {PHONE} oder per E-Mail an {EMAIL}.", "Tel.: {PHONE}"],
    "close": [
        "Mit freundlichen Grüßen\n{NAME}\n{ADDRESS}",
        "Viele Grüße\n{HON}{NAME}\n{PHONE}",
        "Mit freundlichen Grüßen\n{NAME}",
    ],
    "chat": ["hallo, meine karte ist gesperrt, iban {IBAN}", "bin {NAME}, ruft mich an: {PHONE}"],
    "fwd": ["---------- Weitergeleitete Nachricht ---------\nVon: {NAME} <{EMAIL}>\nDatum: {DATE}\n"],
    "quote": ["Am {DATE} schrieb der Kundenservice:\n> Bitte senden Sie uns Ihre Telefonnummer.\n> Ticket {REF}"],
}

# ------------------------------------------------------------------ French
POOLS["fr"] = {
    "open": ["Madame, Monsieur,", "Bonjour,", "À l'attention du service client,"],
    "intro": [
        "je m'appelle {HON}{NAME} et je suis titulaire du compte {IBAN}.",
        "je soussigné(e) {HON}{NAME}, assuré(e) sous le contrat {POLICY}, vous écris.",
        "{HON}{NAME} ici, au sujet de mon compte se terminant par {ACCT4}.",
    ],
    "ids": [
        "Mon numéro de sécurité sociale est le {NIR}.",
        "Ma date de naissance est le {DOB}.",
        "Merci de virer le montant sur l'IBAN {IBAN}.",
        "Le paiement a été fait avec ma carte {CARD}.",
        "Le numéro de sinistre est {CLAIM}.",
        "N° de contrat : {POLICY}",
        "Né le {DOB}.",
    ],
    "complaint": [
        "Le {DATE}, {AMOUNT} EUR ont été prélevés sans mon accord.",
        "J'ai été débité deux fois de {AMOUNT} EUR pour la commande {ORDER}.",
        "Mon ticket précédent {REF} a été clôturé sans solution.",
    ],
    "claim": [
        "Je souhaite déclarer un sinistre survenu le {DATE}, le devis est de {AMOUNT} EUR.",
        "Pouvez-vous me donner l'état du dossier {CLAIM} ?",
    ],
    "update": [
        "Merci de changer mon adresse pour {ADDRESS}.",
        "Mon nouveau numéro de téléphone est le {PHONE}.",
        "Ma nouvelle adresse e-mail est {EMAIL}.",
    ],
    "dispute": ["Je conteste le débit de {AMOUNT} EUR du {DATE} sur ma carte se terminant par {CARD4}."],
    "third": [
        "Mon épouse {NAME2} est co-titulaire du contrat.",
        "Merci de prévenir aussi mon fils {NAME2}.",
        "Le bénéficiaire est {HON}{NAME2}.",
    ],
    "contact": ["Vous pouvez me joindre au {PHONE} ou à {EMAIL}.", "Tél : {PHONE}"],
    "close": ["Cordialement,\n{NAME}\n{ADDRESS}", "Bien à vous,\n{HON}{NAME}\n{PHONE}", "Cordialement,\n{NAME}"],
    "chat": ["bonjour ma carte est bloquée, iban {IBAN}", "c'est {NAME}, appelez-moi au {PHONE}"],
    "fwd": ["---------- Message transféré ---------\nDe : {NAME} <{EMAIL}>\nDate : {DATE}\n"],
    "quote": [
        "Le {DATE}, le service client a écrit :\n> Merci de nous communiquer votre numéro de téléphone.\n> Ticket {REF}"
    ],
}

# ------------------------------------------------------------------ Spanish
POOLS["es"] = {
    "open": ["Estimados señores:", "Hola,", "A la atención del servicio de atención al cliente:"],
    "intro": [
        "me llamo {HON}{NAME} y soy titular de la cuenta {IBAN}.",
        "yo, {HON}{NAME}, tomador de la póliza {POLICY}, les escribo.",
        "les escribe {HON}{NAME} sobre mi cuenta terminada en {ACCT4}.",
    ],
    "ids": [
        "Mi DNI es {DNI}.",
        "Mi fecha de nacimiento es {DOB}.",
        "Por favor, transfieran el importe al IBAN {IBAN}.",
        "El pago se hizo con mi tarjeta {CARD}.",
        "El número de siniestro es {CLAIM}.",
        "N.º de póliza: {POLICY}",
        "NIE: {DNI}",
    ],
    "complaint": [
        "El {DATE} me cobraron {AMOUNT} EUR sin mi consentimiento.",
        "Me cargaron dos veces {AMOUNT} EUR por el pedido {ORDER}.",
        "Mi incidencia anterior {REF} se cerró sin solución.",
    ],
    "claim": [
        "Quiero declarar un siniestro del {DATE}; el presupuesto es de {AMOUNT} EUR.",
        "¿Podrían informarme del estado del siniestro {CLAIM}?",
    ],
    "update": [
        "Por favor, cambien mi dirección a {ADDRESS}.",
        "Mi nuevo teléfono es {PHONE}.",
        "Mi nuevo correo es {EMAIL}.",
    ],
    "dispute": ["No reconozco el cargo de {AMOUNT} EUR del {DATE} en mi tarjeta terminada en {CARD4}."],
    "third": [
        "Mi esposa {NAME2} es beneficiaria de la póliza.",
        "Avisen también a mi hijo {NAME2}.",
        "El cotitular es {HON}{NAME2}.",
    ],
    "contact": ["Pueden contactarme en el {PHONE} o en {EMAIL}.", "Tel.: {PHONE}"],
    "close": ["Atentamente,\n{NAME}\n{ADDRESS}", "Saludos,\n{HON}{NAME}\n{PHONE}", "Un saludo,\n{NAME}"],
    "chat": ["hola, tengo la tarjeta bloqueada, iban {IBAN}", "soy {NAME}, llamadme al {PHONE}"],
    "fwd": ["---------- Mensaje reenviado ---------\nDe: {NAME} <{EMAIL}>\nFecha: {DATE}\n"],
    "quote": ["El {DATE}, Atención al cliente escribió:\n> Por favor, envíenos su número de teléfono.\n> Ticket {REF}"],
}

HONORIFICS = {
    "en": ["Mr. ", "Mrs. ", "Ms. ", "Dr. ", "Shri ", "Smt. "],
    "hi": ["श्री ", "श्रीमती ", "डॉ. "],
    "hi-Latn": ["Shri ", "Smt. ", "Mr. "],
    "de": ["Herr ", "Frau ", "Dr. "],
    "fr": ["M. ", "Mme ", "Dr "],
    "es": ["Sr. ", "Sra. ", "D. "],
}

# Indian names that are also ordinary words (hard case "name is a common word")
WORD_NAMES_IN = [
    "Prem",
    "Sagar",
    "Kiran",
    "Asha",
    "Pooja",
    "Deepak",
    "Suraj",
    "Chanda",
    "Heera",
    "Sona",
    "Sundar",
    "Raja",
]
WORD_NAMES_EU = ["Rose", "Hope", "Will", "Faith", "Mark", "Paz", "Rosa", "Pierre", "Clement", "Constance", "Blanca"]

# National IDs are rarer than other slots in the EU pools; weight them up so each type
# has enough test-split examples to report (spec: flag cells with < 50 entities).
POOLS["de"]["ids"] += [
    "Steuerliche Identifikationsnummer: {TAXID}",
    "Zur Identifikation: Steuer-ID {TAXID}, geboren am {DOB}.",
]
POOLS["fr"]["ids"] += ["N° de sécurité sociale : {NIR}", "Pour m'identifier : NIR {NIR}, né le {DOB}."]
POOLS["es"]["ids"] += ["Adjunto copia de mi DNI {DNI}.", "Para identificarme: DNI {DNI}, nacido el {DOB}."]
