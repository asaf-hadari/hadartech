'use strict';
// הדמויות: אופי, השפעה על השמועה, יכולת ומראה
const TYPES = {
  barista: { job: 'בריסטה', trait: 'מדויקת', speed: 1, heat: 2, truth: 0, say: ['וואלה? אני מעבירה בדיוק מה ששמעתי.', 'רגע, תגיד שוב, מילה במילה.'],
    prefix: 'שמעתי ש', skill: 'קפה כפול', about: 'החום לא יורד 7 שניות' },
  driver: { job: 'נהג מונית', trait: 'מגזים', speed: 1, heat: 16, truth: -13, say: ['אחי, זה עוד כלום. חכה שתשמע!', 'אני הסעתי מישהו שהיה שם!'],
    prefix: 'תשמע סיפור! ', skill: 'הגזמה', about: 'חום +30, אמת ‎-12' },
  grandma: { job: 'אופה', trait: 'אמינה', speed: 0.75, heat: 0, truth: 12, say: ['חמודי, בוא נדייק רגע.', 'אותי לא עובדים. אבל לך אני מאמינה.'],
    prefix: 'נשמה שלי, ', skill: 'סדר בעובדות', about: 'אמת +18, חום ‎-10' },
  influencer: { job: 'יוצר תוכן', trait: 'משדר לכולם', speed: 1, heat: 12, truth: -11, say: ['אוקיי זה עולה לסטורי. עכשיו.', 'חברים, אתם לא מבינים מה קרה!'],
    prefix: 'חברים, בלעדי! ', skill: 'שידור חי', about: 'כל מי שברדיוס 9 מ׳ שומע' },
  physicist: { job: 'פיזיקאית', trait: 'ספקנית', speed: 1, heat: -3, truth: 14, need: 45, say: ['מעניין. הנתונים דווקא מסתדרים.', 'בסדר, השתכנעתי. בינתיים.'],
    prefix: 'בסבירות גבוהה, ', skill: 'בדיקת מקורות', about: 'אמת +18, חום ‎-10' },
  musician: { job: 'מוזיקאי רחוב', trait: 'כריזמטי', speed: 0.95, heat: 6, truth: -4, say: ['יש בזה שיר. אני שומע את הפזמון.', 'יפה. עצוב, אבל יפה.'],
    prefix: 'מספרים ברחוב ש', skill: 'שיר רחוב', about: 'המשתיקים קופאים 5 שניות' },
  courier: { job: 'שליחה', trait: 'מהירה', speed: 1.3, heat: 5, truth: -3, say: ['דבר מהר, יש לי משלוח.', 'קיבלתי. זזה!'],
    prefix: 'בקצרה: ', skill: 'טורבו', about: 'מהירות כפולה 4 שניות' },
  target: { job: '', trait: 'היעד', speed: 1, heat: 0, truth: 0, say: [''], prefix: '', skill: '', about: '' },
  hunter: { job: 'משתיק', trait: 'מוחק שמועות', speed: 1, heat: 0, truth: 0, say: [''], prefix: '', skill: '', about: '' },
};

const S = { a: 0xf0c8a8, b: 0xd9a47c, c: 0xb97a52, d: 0x8a5535, e: 0x5a3423 }; // גוני עור
const LEAD = [
  { type: 'barista', name: 'נועה', fem: 1, skin: S.b, hair: 'bun', hairC: 0x2a1610, top: 0xe9e2d3, leg: 0x26303d, apron: 0x1f5c55, h: 1.0 },
  { type: 'driver', name: 'אבי', skin: S.c, hair: 'short', hairC: 0x3a3532, beard: 0.7, top: 0x7c2f2a, leg: 0x3a3a40, cap: 0x23262b, wide: 1.2, h: 0.99, age: 0.6 },
  { type: 'grandma', name: 'רוזה', fem: 1, skin: S.a, hair: 'bun', hairC: 0xd8d4cc, top: 0x8f4a63, skirt: 0x3a3350, glasses: 1, wide: 1.12, h: 0.92, age: 1 },
  { type: 'influencer', name: 'עידו', skin: S.a, hair: 'quiff', hairC: 0xb98a4a, top: 0xffb52e, leg: 0x20242c, phone: 1, h: 1.03 },
  { type: 'physicist', name: 'תמר', fem: 1, skin: S.d, hair: 'curly', hairC: 0x1a100c, top: 0x2f6f9f, leg: 0x2b2b33, glasses: 1, scarf: 0xe8ddc8, h: 1.01 },
  { type: 'musician', name: 'לני', skin: S.e, hair: 'afro', hairC: 0x120c0a, beard: 0.5, top: 0x4c5a34, leg: 0x4a5a70, guitar: 1, h: 1.05 },
  { type: 'courier', name: 'דנה', fem: 1, skin: S.b, hair: 'long', hairC: 0x7a2f1c, top: 0x18a59a, leg: 0x16181d, pack: 0x18a59a, h: 0.98 },
];
const NAMES = {
  barista: ['שירה', 'מאיה', 'הילה', 'ליאור'], driver: ['מוטי', 'סמיר', 'שלומי', 'בוריס'], grandma: ['מזל', 'לאה', 'טטיאנה'],
  influencer: ['גיא', 'רון', 'עומר', 'תום'], physicist: ['אסתר', 'רננה', 'אביגיל'], musician: ['יואב', 'אדם', 'טספאי', 'נדב'], courier: ['לירון', 'קרן', 'ספיר', 'נטע'],
};
const TOPS = [0xc9553d, 0x2d6a7a, 0xe3c27a, 0x4a4f63, 0xd8d3c8, 0x7a8f56, 0x93415a, 0x3f7f6b, 0x30364a];
const HAIRC = [0x17100d, 0x2a1810, 0x4a2c1a, 0x7a5230, 0x1c1c20];

function makeLook(type, i, rand) {
  const base = LEAD.find((l) => l.type === type), pick = (a) => a[Math.floor(rand() * a.length)];
  const name = NAMES[type][i % NAMES[type].length];
  const hair = base.fem ? pick(['bun', 'long', 'bob', 'curly']) : pick(['short', 'quiff', 'afro', 'short', 'bald']);
  return { ...base, name, hair, skin: pick(Object.values(S)), hairC: base.age === 1 ? 0xc9c4bc : pick(HAIRC), top: pick(TOPS),
    beard: base.fem ? 0 : pick([0, 0.4, 0.8]), h: base.h + (rand() - 0.5) * 0.08, wide: (base.wide || 1) * (0.95 + rand() * 0.14), glasses: rand() < 0.3 ? 1 : 0 };
}
const HUNTER = (i) => ({ type: 'hunter', name: 'משתיק', skin: [S.a, S.b, S.c, S.a][i % 4], hair: i % 2 ? 'bald' : 'short', hairC: 0x141414, top: 0x8d969c, leg: 0x7d868c, shades: 1, suit: 1, wide: 1.1, h: 1.08 });

// שלושת הלילות. כל שמועה בארבע רמות עיוות, מהאמת ועד לאבסורד
const CHAPTERS = [
  { title: 'המאפייה', kind: 'deliver', people: 26, hunters: 0, truth: 50, knowers: 4, time: 0,
    brief: 'רוזה סוגרת מחר את המאפייה ומתביישת לספר. מישהו חייב להגיע לנכד שלה.',
    goal: 'ספר ל־4 אנשים, ואז הגע אל מיכאל עם 50% אמת',
    target: { type: 'target', name: 'מיכאל', job: 'הנכד של רוזה', skin: S.b, hair: 'quiff', hairC: 0x2a1810, beard: 0.4, top: 0x35506b, leg: 0x2a2a2e, h: 1.04, wide: 1 },
    said: ['המאפייה של רוזה נסגרת מחר', 'רוזה עוזבת את השכונה', 'רוזה פותחת סניף בפריז', 'רוזה אפתה לחמנייה שיודעת לדבר'],
    win: 'מיכאל רץ הביתה. בבוקר עמד תור עד סוף הרחוב.' },
  { title: 'הגג', kind: 'spread', people: 32, hunters: 3, truth: 0, knowers: 16, time: 180,
    brief: 'לני מנגן בחצות על גג הקולנוע. אין שלט, אין מודעה. יש רק אותך.',
    goal: 'גרום ל־16 אנשים לדעת לפני חצות',
    said: ['יש הופעה סודית על הגג בחצות', 'זמר ענק מופיע הלילה על הגג', 'הגג נפתח ויוצאת ממנו במה', 'חייזרים מופיעים על הגג, הכניסה חופשית'],
    win: 'הגג התמלא. חלק חיכו לחייזרים, וגם הם נשארו עד הסוף.' },
  { title: 'הכיכר', kind: 'deliver', people: 30, hunters: 5, truth: 75, knowers: 9, time: 0,
    brief: 'הכיכר נמכרת הלילה בחשאי. המשתיקים יצאו לרחובות, ורק עיתונאית אחת עוד ערה.',
    goal: 'הגע אל יעל עם 75% אמת, אחרי ש־9 אנשים יודעים',
    target: { type: 'target', name: 'יעל', job: 'עיתונאית', fem: 1, skin: S.c, hair: 'bob', hairC: 0x17100d, top: 0xb8322a, leg: 0x1c1f26, coat: 1, h: 1.02, wide: 1 },
    said: ['הכיכר נמכרת הלילה בחשאי', 'סוגרים את הכיכר לשיפוץ', 'בונים בכיכר נמל תעופה', 'הכיכר היא בעצם ספינה, ומחר היא מפליגה'],
    win: 'הכותרת עלתה בחמש בבוקר. הכיכר נשארה של כולם.' },
];

module.exports = { TYPES, LEAD, CHAPTERS, HUNTER, makeLook };
