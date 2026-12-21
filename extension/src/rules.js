// Permission rules. Same list as rtask/permissions.py; keep the two in step.

export class Halt extends Error {}

const TEXT_SIGNALS = [
  /\bproctor(ed|ing|io|u)?\b/i,
  /\block ?down browser\b/i,
  /\brespondus\b|\bexamsoft\b|\bhonorlock\b|\bsafe exam browser\b/i,
  /\bhono(u)?r (code|pledge)\b/i,
  /\bacademic (integrity|honesty|misconduct)\b/i,
  /\b(no|without)( the)?( use| help| aid| assistance)?( of)? (ai|a\.i\.|artificial intelligence|chatgpt|generative ai)\b/i,
  /\b(ai|artificial intelligence|chatgpt|generative ai)\b[^.\n]{0,60}\b(not (permitted|allowed)|prohibited|forbidden|banned)\b/i,
  /\b(do not|don't|must not|may not|cannot) use\b[^.\n]{0,40}\b(ai|chatgpt|artificial intelligence|outside (help|resources))\b/i,
  /\bthis (is a|quiz is|test is|assessment is) graded\b/i,
  /\b(timed|graded|secure|supervised) (exam|examination|assessment|quiz|test|assignment)\b/i,
  /\bcounts? (toward|towards|for)\b[^.\n]{0,40}\b(grade|final score|certificate|certification|selection|hiring)\b/i,
  /\bverify (that )?you are (a )?human\b|\bi'?m not a robot\b/i,
  // Arabic
  /(ممنوع|يمنع|يُمنع|لا يسمح|لا يُسمح|غير مسموح|يحظر|يُحظر|محظور)[^.\n]{0,50}(الذكاء الاصطناعي|ذكاء اصطناعي|شات ?جي ?بي ?تي|المساعدة الخارجية|مساعدة خارجية)/i,
  /(الذكاء الاصطناعي|ذكاء اصطناعي)[^.\n]{0,50}(ممنوع|غير مسموح|محظور|لا يسمح|لا يُسمح)/i,
  /(بدون|دون) (استخدام|مساعدة|الاستعانة ب)[^.\n]{0,10}(الذكاء الاصطناعي|ذكاء اصطناعي)/i,
  /(اختبار|امتحان) (مراقب|مُراقَب|مقيم|مُقيَّم|نهائي|رسمي|موقوت)/i,
  /(النزاهة|الأمانة) (الأكاديمية|العلمية)|ميثاق الشرف/i,
  /(يحتسب|يُحتسب|تحتسب|تُحتسب|يدخل|تدخل)[^.\n]{0,20}(الدرجة|الدرجات|التقييم|المعدل|الشهادة|القبول|الاختيار|التوظيف)/i,
  /لست روبوت|تحقق من أنك (إنسان|انسان)/i,
];
// Checked only against title, headings and URL, since questions may mention exams.
const HEADING_SIGNALS = [
  /\b(final|mid-?term|entrance|certification|licensing|placement) (exam|examination|test|assessment)\b/i,
  /\bexam(ination)?\b/i,
  /امتحان|اختبار (نهائي|منتصف الفصل|القبول|قبول|تحديد المستوى)|الاختبار النهائي/i,
];

const FORBIDDEN = /^\W*(buy|pay|purchase|place order|check ?out|subscribe|donate|delete|remove account|sign out|log ?out|accept (all|cookies|terms)|i agree|agree|clear (form|all( answers)?)|reset( form)?|start over)\b/i;
const FINAL = /^\W*(submit|finish|hand in|turn in|end (quiz|test|attempt|assignment)|complete (quiz|test|attempt|assignment))\b/i;
const PER_QUESTION = /^\W*submit (my |this |your )?(answer|response)\W*$/i;

export function findRestriction({ url, title, headings, text }) {
  const all = [title, headings, text].join('\n');
  for (const re of TEXT_SIGNALS) { const m = all.match(re); if (m) return m[0]; }
  const words = new URL(url).pathname.replace(/[/_\-.]+/g, ' ');
  for (const re of HEADING_SIGNALS) { const m = [title, headings, words].join('\n').match(re); if (m) return m[0]; }
  return null;
}

/** 'ok', 'forbidden' (never press) or 'final' (needs the person's go-ahead). */
export function controlRule(label, role, flaggedFinal) {
  if (['radio', 'checkbox', 'option', 'select', 'text'].includes(role)) return 'ok';
  if (FORBIDDEN.test(label)) return 'forbidden';
  return flaggedFinal || (FINAL.test(label) && !PER_QUESTION.test(label)) ? 'final' : 'ok';
}
