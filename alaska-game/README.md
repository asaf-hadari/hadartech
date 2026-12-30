# הישרדות באלסקה

משחק הישרדות תלת־ממדי בדפדפן, כתוב ב-CommonJS (‏`.cjs`) ו-WebGL2, ללא ספריות חיצוניות.

```bash
npm start       # http://localhost:3000
npm test        # בדיקות חוקי המשחק
npm run build   # קובץ יחיד: dist/index.html
```

המטרה: לאסוף חמישה חלקי רדיו ברחבי העולם, לחזור לבקתה ולהזעיק מסוק.

| קובץ | תפקיד |
|---|---|
| `src/world.cjs` | יצירת השטח, העצים, האגמים והחיות לפי seed |
| `src/game.cjs` | חוקי המשחק, ללא תלות בדפדפן |
| `src/models.cjs` | המודלים התלת־ממדיים |
| `src/render.cjs` | תצוגת WebGL2 |
| `src/main.cjs` | קלט, מצלמה, ממשק וקול |
| `bundle.cjs`, `server.cjs` | אריזה ושרת מקומי |
