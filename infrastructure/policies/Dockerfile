FROM openpolicyagent/opa:1.0.1-static
COPY *.rego /policies/
EXPOSE 8181
ENTRYPOINT ["/opa"]
CMD ["run", "--server", "--addr=0.0.0.0:8181", "/policies"]
