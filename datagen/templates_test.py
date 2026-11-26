"""SEALED test-split sentence pools.

Different wording from datagen/templates.py on purpose: the rules (system A) and the
hybrid merge were written and tuned only against the main pools (train/dev).
Do not tune detectors on letters built from these pools (gate G3).
Same pool names and slot keys as templates.py.
"""

from __future__ import annotations

TEST_POOLS: dict[str, dict[str, list[str]]] = {}

TEST_POOLS["en"] = {
    "open": ["Good morning,", "Attn: Grievance Redressal Cell", "Subject: Urgent - unauthorised debit", "Hi there,"],
    "intro": [
        "Writing on behalf of myself, {HON}{NAME}, regarding savings a/c no {ACCT}.",
        "Customer name: {HON}{NAME} | Account: {ACCT}",
        "{HON}{NAME} here — my account (last four digits {ACCT4}) has an issue.",
        "Policyholder {HON}{NAME}, policy ref {POLICY}, requesting help.",
    ],
    "ids": [
        "Permanent Account Number: {PAN}",
        "UID / Aadhaar card no. {AADHAAR} is linked to the account.",
        "PAN no. is {PAN}, Adhar {AADHAAR}.",
        "Born {DOB}.",
        "D.O.B: {DOB}",
        "Branch code {IFSC}.",
        "Send the money back via UPI to {UPI} please.",
        "Card used: {CARD}",
        "This relates to claim {CLAIM}.",
        "Insurance policy {POLICY} renewed last year.",
        "Beneficiary account {ACCT}, IFSC {IFSC}.",
    ],
    "complaint": [
        "Rs. {AMOUNT} vanished from my balance on {DATE}.",
        "Order id {ORDER} was refunded to the wrong source.",
        "UTR {TXN} — the bank says success, merchant says failed.",
        "Your agent closed complaint {REF} without calling me back.",
    ],
    "claim": [
        "Admitted to hospital on {DATE}, total bill Rs {AMOUNT}, cashless was denied.",
        "Accident on {DATE}; the garage quoted Rs {AMOUNT}.",
        "No update yet on {CLAIM} even after 30 days.",
    ],
    "update": [
        "Current residential address: {ADDRESS}",
        "We shifted to {ADDRESS} last month, please record it.",
        "New mobile — {PHONE}",
        "Correspondence email should now be {EMAIL}.",
    ],
    "dispute": [
        "Card {CARD} was charged Rs {AMOUNT} on {DATE} by a merchant I have never used.",
        "Unknown debit of Rs {AMOUNT} ({TXN}) on the card that ends with {CARD4}.",
    ],
    "third": [
        "{NAME2}, my spouse, is the registered nominee.",
        "Kindly loop in my brother {NAME2} who handles my paperwork.",
        "The co-applicant {HON}{NAME2} has also signed.",
        "Nominee details: {NAME2}",
    ],
    "contact": [
        "Reachable at {PHONE} (WhatsApp too) / {EMAIL}",
        "Ph: {PHONE}",
        "My number {PHONE}.",
        "Write to {EMAIL}.",
    ],
    "close": [
        "Warm regards\n{NAME}\nMob {PHONE}",
        "Best,\n{HON}{NAME}",
        "Thank you,\n{NAME}\n{ADDRESS}",
        "-- \n{NAME}",
    ],
    "chat": [
        "card ending {CARD4} blocked?? pan is {PAN}",
        "pls send refund to {UPI}",
        "{NAME} here, ring me at {PHONE}",
        "adhar {AADHAAR}, kyc still not done",
    ],
    "fwd": ["Begin forwarded message:\nSender: {NAME} <{EMAIL}>\nSent: {DATE}\n"],
    "quote": [
        "-----Original Message-----\nFrom: Support\nSent: {DATE}\n> Please confirm your PAN and registered number.\n> Case {REF}"
    ],
}

TEST_POOLS["hi"] = {
    "open": ["आदरणीय महोदय,", "विषय: अनधिकृत लेनदेन", "नमस्कार,"],
    "intro": [
        "मैं, {HON}{NAME}, बचत खाता क्रमांक {ACCT} का धारक हूँ।",
        "ग्राहक का नाम: {HON}{NAME}",
        "{HON}{NAME} की ओर से यह शिकायत है, खाते के अंतिम अंक {ACCT4} हैं।",
    ],
    "ids": [
        "पैन कार्ड नंबर {PAN} है।",
        "आधार कार्ड क्रमांक: {AADHAAR}",
        "जन्म: {DOB}",
        "बैंक शाखा कोड {IFSC}",
        "रिफंड UPI {UPI} पर भेजें।",
        "इस्तेमाल हुआ कार्ड: {CARD}",
        "बीमा पॉलिसी {POLICY} पिछले साल नवीनीकृत हुई।",
        "क्लेम {CLAIM} पर अभी तक कोई जवाब नहीं।",
    ],
    "complaint": ["{DATE} को खाते से ₹{AMOUNT} गायब हो गए।", "UTR {TXN} सफल दिख रहा है पर व्यापारी को पैसा नहीं मिला।"],
    "claim": ["{DATE} को दुर्घटना हुई, मरम्मत का खर्च ₹{AMOUNT} है।"],
    "update": ["वर्तमान पता: {ADDRESS}", "नया मोबाइल — {PHONE}", "ईमेल अब {EMAIL} रखें।"],
    "dispute": ["कार्ड {CARD} पर {DATE} को ₹{AMOUNT} का अनजान शुल्क लगा।"],
    "third": ["{NAME2}, मेरे पति, नामांकित व्यक्ति हैं।", "मेरे भाई {NAME2} कागज़ात देखते हैं।"],
    "contact": ["फ़ोन: {PHONE}", "मेरा नंबर {PHONE} है, ईमेल {EMAIL}"],
    "close": ["शुभकामनाओं सहित\n{NAME}\nमो. {PHONE}", "आपका विश्वासी\n{HON}{NAME}"],
    "chat": ["कार्ड {CARD4} वाला ब्लॉक है?? पैन {PAN}", "{NAME} बोल रहा हूँ, {PHONE} पर फ़ोन करें"],
    "fwd": ["अग्रेषित संदेश:\nभेजने वाला: {NAME} <{EMAIL}>\n"],
    "quote": ["-----मूल संदेश-----\n> कृपया अपना पैन बताएं।\n> केस {REF}"],
}

TEST_POOLS["hi-Latn"] = {
    "open": ["Sir ji namaskar,", "Subject: paisa kat gaya", "Hello ji,"],
    "intro": [
        "Main {HON}{NAME}, mera savings a/c no {ACCT} hai.",
        "Customer ka naam: {HON}{NAME}",
        "{HON}{NAME} yahan se, account ke last 4 digit {ACCT4} hain.",
    ],
    "ids": [
        "PAN card number {PAN} hai.",
        "Adhar card no: {AADHAAR}",
        "Janam tithi {DOB}",
        "Branch code {IFSC} hai.",
        "Paisa wapas UPI {UPI} pe bhej do.",
        "Card jo use hua: {CARD}",
        "Bima policy {POLICY} pichle saal renew hui thi.",
        "Claim {CLAIM} pe abhi tak koi jawab nahi.",
    ],
    "complaint": [
        "{DATE} ko account se Rs {AMOUNT} gayab ho gaye.",
        "UTR {TXN} success dikha raha hai par merchant ko paisa nahi mila.",
    ],
    "claim": ["{DATE} ko accident hua, repair ka kharcha Rs {AMOUNT} hai."],
    "update": ["Abhi ka address: {ADDRESS}", "Naya mobile — {PHONE}", "Email ab {EMAIL} rakho."],
    "dispute": ["Card {CARD} pe {DATE} ko Rs {AMOUNT} ka anjaan charge laga."],
    "third": ["{NAME2}, mere pati, nominee hain.", "Mere bhai {NAME2} saare papers dekhte hain."],
    "contact": ["Phone: {PHONE}", "Mera number {PHONE} hai, email {EMAIL}"],
    "close": ["Shukriya\n{NAME}\nMob {PHONE}", "Aapka\n{HON}{NAME}"],
    "chat": ["card {CARD4} wala block hai kya?? pan {PAN}", "{NAME} bol raha hu, {PHONE} pe call karo"],
    "fwd": ["Forwarded:\nSender: {NAME} <{EMAIL}>\n"],
    "quote": ["-----Original Message-----\n> Apna PAN confirm karein.\n> Case {REF}"],
}

TEST_POOLS["de"] = {
    "open": ["Liebes Service-Team,", "Betreff: Unberechtigte Abbuchung", "Moin,"],
    "intro": [
        "als Kontoinhaber ({HON}{NAME}) wende ich mich an Sie; meine IBAN: {IBAN}.",
        "Kunde: {HON}{NAME}",
        "{HON}{NAME} am Apparat – es geht um das Konto, Endziffern {ACCT4}.",
    ],
    "ids": [
        "Steuernummer (IdNr.): {TAXID}",
        "Geb. {DOB}",
        "Erstattung bitte an {IBAN}.",
        "Verwendete Kreditkarte: {CARD}",
        "Vorgangsnummer Schaden: {CLAIM}",
        "Vertrag {POLICY} wurde letztes Jahr verlängert.",
        "Meine IdNr lautet {TAXID}, geb. am {DOB}.",
    ],
    "complaint": [
        "Am {DATE} sind {AMOUNT} EUR einfach verschwunden.",
        "Die Rückerstattung zu Auftrag {ORDER} ging an die falsche Quelle.",
    ],
    "claim": ["Unfall am {DATE}; die Werkstatt verlangt {AMOUNT} EUR."],
    "update": [
        "Aktuelle Wohnanschrift: {ADDRESS}",
        "Wir sind nach {ADDRESS} umgezogen.",
        "Neue Handynummer – {PHONE}",
        "Bitte künftig an {EMAIL} schreiben.",
    ],
    "dispute": ["Auf der Karte {CARD} wurden am {DATE} {AMOUNT} EUR von einem unbekannten Händler belastet."],
    "third": [
        "{NAME2}, meine Ehefrau, ist ebenfalls versichert.",
        "Mein Bruder {NAME2} kümmert sich um die Unterlagen.",
    ],
    "contact": ["Mobil: {PHONE}", "Erreichbar unter {PHONE} bzw. {EMAIL}"],
    "close": [
        "Beste Grüße\n{NAME}\nMobil {PHONE}",
        "Danke und Gruß\n{HON}{NAME}",
        "Herzliche Grüße\n{NAME}\n{ADDRESS}",
    ],
    "chat": ["karte gesperrt?? meine iban {IBAN}", "{NAME} hier, bitte rückruf unter {PHONE}"],
    "fwd": ["Anfang der weitergeleiteten Nachricht:\nAbsender: {NAME} <{EMAIL}>\n"],
    "quote": ["-----Ursprüngliche Nachricht-----\n> Bitte bestätigen Sie Ihre Telefonnummer.\n> Fall {REF}"],
}

TEST_POOLS["fr"] = {
    "open": ["Chère équipe,", "Objet : prélèvement non autorisé", "Salut,"],
    "intro": [
        "titulaire du compte {IBAN}, je ({HON}{NAME}) vous contacte.",
        "Client : {HON}{NAME}",
        "{HON}{NAME} à l'appareil, pour le compte finissant par {ACCT4}.",
    ],
    "ids": [
        "N° INSEE : {NIR}",
        "Date de naissance : {DOB}",
        "Remboursement sur {IBAN} SVP.",
        "Carte utilisée : {CARD}",
        "Référence du dossier sinistre : {CLAIM}",
        "Le contrat {POLICY} a été renouvelé l'an dernier.",
        "Sécu {NIR}, naissance le {DOB}.",
    ],
    "complaint": [
        "Le {DATE}, {AMOUNT} EUR ont disparu de mon solde.",
        "Le remboursement de la commande {ORDER} est parti au mauvais endroit.",
    ],
    "claim": ["Accident le {DATE} ; le garage demande {AMOUNT} EUR."],
    "update": [
        "Adresse actuelle : {ADDRESS}",
        "Nous avons déménagé au {ADDRESS}.",
        "Nouveau portable : {PHONE}",
        "Écrivez-moi désormais à {EMAIL}.",
    ],
    "dispute": ["Ma carte {CARD} a été débitée de {AMOUNT} EUR le {DATE} par un commerçant inconnu."],
    "third": ["{NAME2}, mon conjoint, est aussi assuré.", "Mon frère {NAME2} gère mes papiers."],
    "contact": ["Portable : {PHONE}", "Joignable au {PHONE} ou par mail {EMAIL}"],
    "close": ["Bien cordialement\n{NAME}\nTél. {PHONE}", "Merci d'avance\n{HON}{NAME}", "Amitiés\n{NAME}\n{ADDRESS}"],
    "chat": ["carte bloquée ?? mon iban {IBAN}", "{NAME} ici, rappelez-moi au {PHONE}"],
    "fwd": ["Début du message réexpédié :\nExpéditeur : {NAME} <{EMAIL}>\n"],
    "quote": ["-----Message d'origine-----\n> Merci de confirmer votre numéro.\n> Dossier {REF}"],
}

TEST_POOLS["es"] = {
    "open": ["Buenos días,", "Asunto: cargo no autorizado", "Equipo de soporte:"],
    "intro": [
        "como titular ({HON}{NAME}) de la cuenta {IBAN} me dirijo a ustedes.",
        "Cliente: {HON}{NAME}",
        "{HON}{NAME} al habla, por la cuenta acabada en {ACCT4}.",
    ],
    "ids": [
        "Documento de identidad: {DNI}",
        "F. nacimiento: {DOB}",
        "Devolución a {IBAN}, por favor.",
        "Tarjeta usada: {CARD}",
        "Expediente de siniestro: {CLAIM}",
        "La póliza {POLICY} se renovó el año pasado.",
        "Mi documento {DNI}, nací el {DOB}.",
    ],
    "complaint": [
        "El {DATE} desaparecieron {AMOUNT} EUR de mi saldo.",
        "El reembolso del pedido {ORDER} fue a otra cuenta.",
    ],
    "claim": ["Accidente el {DATE}; el taller pide {AMOUNT} EUR."],
    "update": [
        "Domicilio actual: {ADDRESS}",
        "Nos mudamos a {ADDRESS}.",
        "Móvil nuevo: {PHONE}",
        "Escríbanme a {EMAIL} a partir de ahora.",
    ],
    "dispute": ["En la tarjeta {CARD} me cargaron {AMOUNT} EUR el {DATE} de un comercio desconocido."],
    "third": ["{NAME2}, mi pareja, también está asegurada.", "Mi hermano {NAME2} lleva mis papeles."],
    "contact": ["Móvil: {PHONE}", "Localizable en el {PHONE} o en {EMAIL}"],
    "close": ["Muchas gracias\n{NAME}\nTel. {PHONE}", "Saludos cordiales\n{HON}{NAME}", "Un abrazo\n{NAME}\n{ADDRESS}"],
    "chat": ["tarjeta bloqueada?? mi iban {IBAN}", "{NAME} aquí, llamadme al {PHONE}"],
    "fwd": ["Mensaje reenviado:\nRemitente: {NAME} <{EMAIL}>\n"],
    "quote": ["-----Mensaje original-----\n> Confirme su teléfono, por favor.\n> Caso {REF}"],
}
