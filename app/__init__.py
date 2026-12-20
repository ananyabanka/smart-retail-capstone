# Office network: it inspects HTTPS, so trust the certificates Windows/macOS already trust.
import truststore

truststore.inject_into_ssl()
