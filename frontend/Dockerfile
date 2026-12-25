FROM node:22-alpine AS build
WORKDIR /w
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build
FROM node:22-alpine
WORKDIR /w
ENV NODE_ENV=production HOSTNAME=0.0.0.0
COPY --from=build /w/.next/standalone ./
COPY --from=build /w/.next/static ./.next/static
COPY --from=build /w/public ./public
CMD ["node", "server.js"]
