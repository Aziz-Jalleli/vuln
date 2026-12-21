package tn.vulnexus.auth.service;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.mail.SimpleMailMessage;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.stereotype.Service;
import tn.vulnexus.auth.config.AuthProperties;

@Service
public class EmailService {
    private static final Logger log = LoggerFactory.getLogger(EmailService.class);
    private final JavaMailSender mailSender;
    private final AuthProperties props;

    public EmailService(JavaMailSender mailSender, AuthProperties props) {
        this.mailSender = mailSender;
        this.props = props;
    }

    /** Never throws: a mail problem must not break registration (the user can ask for a new email). */
    public void sendVerification(String to, String token) {
        String link = String.format(props.verifyUrlTemplate(), token);
        if (props.mailFrom().isBlank()) {
            log.warn("MAIL_USERNAME is not configured: verification email to {} was not sent.", to);
            if (props.logVerificationLinks()) log.warn("DEV ONLY verification link for {}: {}", to, link);
            return;
        }
        try {
            SimpleMailMessage message = new SimpleMailMessage();
            message.setFrom(props.mailFrom());
            message.setTo(to);
            message.setSubject("Vulnexus: confirm your email address");
            message.setText("Welcome to Vulnexus.\n\nConfirm your email address by opening this link (valid 24 hours):\n"
                    + link + "\n\nIf you did not create this account, ignore this message.");
            mailSender.send(message);
        } catch (Exception e) {
            log.error("Could not send the verification email to {}: {}", to, e.getClass().getSimpleName());
        }
    }
}
