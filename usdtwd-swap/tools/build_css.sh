# 只有改 template.html 的 class 時才需要重建樣式：npm i tailwindcss@3 後執行
npx tailwindcss -c tailwind.config.js -i tw.css -o ../assets/style.css --minify
