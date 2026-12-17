export const PRIVACY_LAST_UPDATED = '17 DECEMBER 2026';

export interface PrivacySection {
  label: string;
  body: string;
}

export const PRIVACY_SECTIONS: PrivacySection[] = [
  {
    label: 'Information We Collect',
    body: `When you create an account, we collect your name, email address, phone number, and CNIC number, and store them via our authentication provider, Supabase. Your CNIC is collected for identity verification purposes related to tax filing and is not shared with any party other than what is described in this policy.`,
  },
  {
    label: 'How We Process Your Documents',
    body: `When you upload a document, it is opened in your browser: the PDF's text is read, or text recognition (OCR) runs on a photo, and the check that the document is yours runs there too. The file itself never leaves your device. The extracted text is then sent to SAHARA's document reader, which finds the figures (such as gross salary or tax deducted) and sends them back; the reader does not store, cache or log the text. Once you review and confirm the figures, they are saved on your device using your browser's built-in storage. We do not upload your documents themselves to our servers.`,
  },
  {
    label: 'CNIC Verification Photo',
    body: `During sign-up, you are asked to upload a photo of your CNIC so we can check that it is consistent with the name and CNIC number you typed. This check runs entirely in your browser using on-device text recognition — the photo itself is never uploaded to our servers or stored anywhere, including on your own device, once the check completes. This is a best-effort consistency check, not a verified identity check: it can be fooled, and it can also incorrectly flag a genuine match as a mismatch due to OCR misreads. It should not be relied on as proof of identity for legal or compliance purposes.`,
  },
  {
    label: 'How the AI Tax Consultant Works',
    body: `When you use the chat feature, your message and the relevant extracted figures from your saved documents (such as salary amount and pay period) are sent to our backend so the AI consultant can generate a grounded answer. This is the one point in the product where your financial figures leave your device. Your original document images are never sent, only the fields you have already reviewed and confirmed.`,
  },
  {
    label: 'Where Your Data Lives',
    body: `Account information (name, email, phone, CNIC) is stored with Supabase. So are the assets and debts you save in My assets, and each return you approve in Sahara; only your own account can read them. Documents and extracted financial fields are stored locally on your own device and are not backed up to our servers. Chat history is also stored locally on your device. If you clear your browser data or switch devices, locally stored documents and chat history will not carry over.`,
  },
  {
    label: 'Your Choices',
    body: `You can change or remove anything in My assets at any time. You can delete any saved document at any time from the Filed Documents screen, and delete any chat conversation from the chat sidebar. Both actions remove the data from your device immediately. To delete your account and associated profile information, contact us using the details below.`,
  },
  {
    label: 'Cookies & Sessions',
    body: `We use a session cookie managed by Supabase to keep you signed in. We do not use advertising or third-party tracking cookies.`,
  },
  {
    label: 'Third-Party Services',
    body: `We rely on Supabase for authentication and account storage, and an AI language model provider to power the tax consultant chat feature. These providers process the minimum data necessary to perform their function and do not have standing access to your locally stored documents.`,
  },
  {
    label: 'Changes to This Policy',
    body: `If this policy changes in a way that affects how your data is handled, we will update the date at the top of this page and, where the change is material, notify you directly.`,
  },
  {
    label: 'Contact',
    body: `Questions about this policy or requests regarding your data can be sent to privacy@sahara-tax.example.`,
  },
];