package tn.vulnexus.analyse_depot.exception;

public class InvalidManifestException extends RuntimeException {
    public InvalidManifestException(String message) { super(message); }
    public InvalidManifestException(String message, Throwable cause) { super(message, cause); }
}
