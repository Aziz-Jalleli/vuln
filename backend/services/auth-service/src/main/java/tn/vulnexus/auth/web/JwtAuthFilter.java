package tn.vulnexus.auth.web;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
import tn.vulnexus.auth.service.AccessClaims;
import tn.vulnexus.auth.service.JwtService;
import tn.vulnexus.auth.service.TokenStore;

import java.io.IOException;
import java.util.Optional;

/** auth-service checks the token itself and does not trust headers added by the gateway. */
@Component
public class JwtAuthFilter extends OncePerRequestFilter {
    private final JwtService jwt;
    private final TokenStore tokens;

    public JwtAuthFilter(JwtService jwt, TokenStore tokens) {
        this.jwt = jwt;
        this.tokens = tokens;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String header = request.getHeader("Authorization");
        if (header != null && header.startsWith("Bearer ")) {
            Optional<AccessClaims> claims = jwt.verify(header.substring(7));
            if (claims.isPresent() && !tokens.isAccessTokenVoid(claims.get().userId(), claims.get().issuedAt())) {
                var authorities = claims.get().permissions().stream().map(SimpleGrantedAuthority::new).toList();
                SecurityContextHolder.getContext().setAuthentication(
                        new UsernamePasswordAuthenticationToken(claims.get(), null, authorities));
            }
        }
        chain.doFilter(request, response);
    }
}
