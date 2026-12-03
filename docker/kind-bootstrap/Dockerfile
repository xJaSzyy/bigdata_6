FROM docker:27-cli

ARG KIND_VERSION=v0.23.0
ARG KUBECTL_VERSION=v1.27.3
ARG HELM_VERSION=v3.14.0
ARG TARGETARCH

RUN apk add --no-cache bash curl jq openssl

RUN curl -fsSL "https://kind.sigs.k8s.io/dl/${KIND_VERSION}/kind-linux-${TARGETARCH}" \
        -o /usr/local/bin/kind \
    && chmod +x /usr/local/bin/kind \
    && curl -fsSL "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/${TARGETARCH}/kubectl" \
        -o /usr/local/bin/kubectl \
    && chmod +x /usr/local/bin/kubectl \
    && curl -fsSL "https://get.helm.sh/helm-${HELM_VERSION}-linux-${TARGETARCH}.tar.gz" \
        -o /tmp/helm.tgz \
    && tar -xzf /tmp/helm.tgz -C /tmp \
    && mv "/tmp/linux-${TARGETARCH}/helm" /usr/local/bin/helm \
    && chmod +x /usr/local/bin/helm \
    && rm -rf /tmp/helm.tgz "/tmp/linux-${TARGETARCH}"

COPY scripts/kind-bootstrap.sh /usr/local/bin/kind-bootstrap.sh
RUN chmod +x /usr/local/bin/kind-bootstrap.sh

ENTRYPOINT ["/usr/local/bin/kind-bootstrap.sh"]
