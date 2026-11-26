FROM mcr.microsoft.com/playwright:v1.58.0-noble

ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 \
    NODE_ENV=production \
    PORT=3005

WORKDIR /app

COPY package.json ./
RUN npm install --omit=dev --no-audit --no-fund

COPY server.js ./
RUN chown -R pwuser:pwuser /app

USER pwuser

EXPOSE 3005

CMD ["node", "server.js"]
