FROM php:8.4-apache
RUN apt-get update && apt-get install -y --no-install-recommends libgettextpo-dev sqlite3 locales \
      python3 python3-requests python3-paho-mqtt python3-cryptography python3-serial-asyncio python3-serial \
      sudo procps \
 && sed -i 's/^# *de_DE.UTF-8/de_DE.UTF-8/; s/^# *en_GB.UTF-8/en_GB.UTF-8/' /etc/locale.gen && locale-gen \
 && docker-php-ext-install gettext \
 && rm -rf /var/lib/apt/lists/*
ENV APACHE_DOCUMENT_ROOT=/var/www
RUN sed -ri 's!/var/www/html!/var/www!g' /etc/apache2/sites-available/*.conf /etc/apache2/apache2.conf \
 && echo "date.timezone=Europe/Berlin" > /usr/local/etc/php/conf.d/tz.ini \
 && echo "Europe/Berlin" > /etc/timezone \
 && echo 'www-data ALL=NOPASSWD:/var/sudowebscript.sh' > /etc/sudoers.d/99_pi-ager && chmod 440 /etc/sudoers.d/99_pi-ager
COPY start.sh /usr/local/bin/piager-start
CMD ["/usr/local/bin/piager-start"]
