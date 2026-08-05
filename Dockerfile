FROM alpine:3.21

# 设置上海时区
RUN apk add tzdata && cp /usr/share/zoneinfo/Asia/Shanghai /etc/localtime && echo Asia/Shanghai > /etc/timezone

# 使用国内镜像源，安装 Python3 + CA 证书
RUN sed -i 's/dl-cdn.alpinelinux.org/mirrors.tencent.com/g' /etc/apk/repositories \
&& apk add --update --no-cache python3 ca-certificates \
&& rm -rf /var/cache/apk/*

# 拷贝所有文件
COPY . /app
WORKDIR /app

# app.py 使用纯标准库，无需 pip install

# 启动估值仪表盘（监听 8080 端口）
CMD ["python3", "app.py"]
