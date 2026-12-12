FROM freqtradeorg/freqtrade:stable

USER root
WORKDIR /freqtrade
COPY --chown=ftuser:ftuser user_data /freqtrade/user_data
COPY render-entrypoint.sh /freqtrade/render-entrypoint.sh
COPY render-monitor.py /freqtrade/render-monitor.py
RUN chmod 755 /freqtrade/render-entrypoint.sh /freqtrade/render-monitor.py \
    && mkdir -p /var/data \
    && chown -R ftuser:ftuser /var/data /freqtrade/user_data
EXPOSE 10000
USER ftuser
ENTRYPOINT ["/freqtrade/render-entrypoint.sh"]
