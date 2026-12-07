import type { EntityType } from "./types";

/** Placeholder labels (docs/project_brief.md 6.2): internal types stay, only the token text is short. */
const SHORT: Partial<Record<EntityType, string>> = {
  PHONE_IN: "PHONE",
  PHONE_EU: "PHONE",
  ACCOUNT_NO: "ACCT",
  POLICY_NO: "POLICY",
  CLAIM_NO: "CLAIM",
  DE_TAXID: "TAXID",
  FR_NIR: "NIR",
  ES_DNI: "DNI",
  ROUTING_NO: "ROUTING",
  UK_NINO: "NINO",
  SORT_CODE: "SORTCODE",
  PHONE_INTL: "PHONE",
  CUSTOM: "TERM",
  US_SSN: "SSN",
  US_ITIN: "ITIN",
  US_EIN: "EIN",
  US_ROUTING: "ROUTING",
  US_PASSPORT: "PASSPORT",
  PHONE_US: "PHONE",
};

export function labelFor(type: EntityType): string {
  return SHORT[type] ?? type;
}

export type Category = "person" | "govid" | "finance" | "contact";

const CATEGORY: Record<EntityType, Category> = {
  NAME: "person", ADDRESS: "person", DOB: "person", ORG: "person", LOCATION: "person",
  PAN: "govid", AADHAAR: "govid", DE_TAXID: "govid", FR_NIR: "govid", ES_DNI: "govid",
  GSTIN: "govid", VOTER_ID: "govid", PASSPORT_IN: "govid", DL_IN: "govid", VAT_ID: "govid",
  ACCOUNT_NO: "finance", CARD: "finance", IBAN: "finance", IFSC: "finance", UPI: "finance",
  POLICY_NO: "finance", CLAIM_NO: "finance",
  PHONE_IN: "contact", PHONE_EU: "contact", EMAIL: "contact",
  SSN: "govid", UK_NINO: "govid", ROUTING_NO: "finance", SORT_CODE: "finance", PHONE_INTL: "contact",
  CUSTOM: "finance",
  US_SSN: "govid", US_ITIN: "govid", US_EIN: "govid", US_PASSPORT: "govid", US_ROUTING: "finance", PHONE_US: "contact",
};

export function categoryOf(type: EntityType): Category {
  return CATEGORY[type];
}

export const CATEGORY_NAME: Record<Category, string> = {
  person: "Person",
  govid: "Government ID",
  finance: "Bank and policy",
  contact: "Contact",
};

const FRIENDLY: Partial<Record<EntityType, string>> = {
  NAME: "Name",
  ADDRESS: "Address",
  DOB: "Date of birth",
  PAN: "PAN",
  AADHAAR: "Aadhaar",
  PHONE_IN: "Phone (India)",
  PHONE_EU: "Phone (EU)",
  ACCOUNT_NO: "Account no.",
  CARD: "Card no.",
  EMAIL: "Email",
  IBAN: "IBAN",
  IFSC: "IFSC",
  UPI: "UPI ID",
  POLICY_NO: "Policy no.",
  CLAIM_NO: "Claim no.",
  DE_TAXID: "German tax ID",
  FR_NIR: "French social security no.",
  ES_DNI: "Spanish DNI / NIE",
  GSTIN: "GSTIN",
  VOTER_ID: "Voter ID",
  PASSPORT_IN: "Passport (India)",
  DL_IN: "Driving licence (India)",
  VAT_ID: "VAT ID",
  ORG: "Organisation",
  LOCATION: "Location",
  SSN: "US Social Security no.",
  ROUTING_NO: "US routing no.",
  UK_NINO: "UK National Insurance no.",
  SORT_CODE: "UK sort code",
  PHONE_INTL: "Phone (US / UK)",
  CUSTOM: "Private term",
  US_SSN: "US Social Security no.",
  US_ITIN: "US taxpayer ID (ITIN)",
  US_EIN: "US employer ID (EIN)",
  US_ROUTING: "US routing no.",
  US_PASSPORT: "Passport (US)",
  PHONE_US: "Phone (US)",
};

export function friendlyType(type: EntityType): string {
  return FRIENDLY[type] ?? type.replace(/_/g, " ");
}

/** Same-value key used by the tokeniser (docs/project_brief.md 4): IDs strip spaces and hyphens and
 * uppercase; names casefold and collapse spaces. */
export function normaliseValue(type: EntityType, value: string): string {
  if (type === "NAME" || type === "ADDRESS") return value.toLowerCase().replace(/\s+/g, " ").trim();
  return value.replace(/[\s-]/g, "").toUpperCase();
}
